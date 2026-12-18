"""No SDK required. Only this module can contact a provider."""

import hashlib
import json
import os
import re
import urllib.request
from pathlib import Path

MODELS = {
    "flash": ("deepseek-flash", 2, 8),
    "pro": ("deepseek-v4-pro", 9, 27),
    "qwen": ("qwen-plus-2025-12-01", 0.8, 2),
}
PROMPT = (
    "你是小镇居民，只能根据自己的观察给每个候选计划评分。"
    "尊重自己的偏好、承诺和时间成本。按计划编号返回0至100的整数。"
    '只输出JSON，例如{"scores":{"A":90,"B":30}}。不可增加或遗漏编号。'
)


def encode(obj):
    return json.dumps(
        obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


def digest(obj):
    return hashlib.sha256(encode(obj).encode()).hexdigest()


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(encode(data), encoding="utf8")
    temp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def validate(scores, plans):
    if not isinstance(scores, dict) or set(scores) != set(plans):
        raise ValueError("candidate mismatch")
    if not all(type(x) is int and 0 <= x <= 100 for x in scores.values()):
        raise ValueError("invalid score")
    return scores


def rule(obs):
    if "topic" in obs:
        return dict.fromkeys(obs["plans"], 50)
    out = {}
    for key, plan in obs["plans"].items():
        value = 50 + plan["net"] / 4
        if plan["activity"] == "rest":
            value += max(0, 50 - obs["energy"])
        else:
            value += 25 * (obs["social"] - 0.4)
            value += 15 * (plan["activity"] == obs["interest"])
            value += (plan["liking"] + plan["trust"] - 100 - plan["conflict"]) / 4
        out[key] = int(max(0, min(100, round(value))))
    return out


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def endpoint(provider):
    if provider == "qwen":
        workspace = os.getenv("DASHSCOPE_WORKSPACE_ID", "")
        if not re.fullmatch(r"[a-zA-Z0-9-]+", workspace):
            raise ValueError("请设置 DASHSCOPE_WORKSPACE_ID（北京业务空间）")
        url = f"https://{workspace}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
        return url, "DASHSCOPE_API_KEY"
    return "https://api.deepseek.com", "DEEPSEEK_API_KEY"


def request(url, token, body):
    req = urllib.request.Request(
        url + "/chat/completions",
        data=encode(body).encode(),
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
        },
    )
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=45) as response:
        return json.load(response)


class Gateway:
    """Append reservation before dispatch. Uncertain requests are never refunded automatically."""

    def __init__(
        self, folder, provider, budget, replay=None, transport=None, limit=100
    ):
        self.path = Path(folder) / "calls.jsonl"
        self.provider = provider
        self.budget = budget
        self.limit = limit
        self.transport = transport
        self.replay = replay
        self.records = {}
        self.returned_model = None
        self.reserved = {}
        self.spent = 0.0
        self.attempts = {}
        self.failures = 0
        self.blocked = False
        source = Path(replay) / "calls.jsonl" if replay else self.path
        if source.exists():
            with source.open(encoding="utf8") as f:
                for line in f:
                    self.track(json.loads(line))
        elif replay:
            raise ValueError("缺少回放日志")
        if not replay and not transport:
            self.url, key = endpoint(provider)
            self.secret = os.environ.get(key, "").strip()
            if not self.secret:
                raise ValueError("未配置 " + key)

    def track(self, row):
        label = row["id"]
        self.spent += row["yuan"] - self.reserved.get(row["ticket"], 0)
        self.reserved[row["ticket"]] = row["yuan"]
        self.attempts[label] = row["attempt"]
        if row.get("scores"):
            self.records[label] = row
        elif row.get("error"):
            self.failures += 1
            if row["attempt"] == 2:
                self.records[label] = row
        if row.get("actual"):
            if self.returned_model and row["actual"] != self.returned_model:
                raise RuntimeError("模型版本发生切换，批次已停止")
            self.returned_model = row["actual"]
        if row.get("fatal"):
            self.blocked = True

    def log(self, row):
        with self.path.open("a", encoding="utf8") as f:
            f.write(encode(row) + "\n")
            f.flush()
            os.fsync(f.fileno())
        self.track(row)

    def report(self):
        return {
            "requests": len(self.reserved),
            "failed_attempts": self.failures,
            "yuan_including_unresolved": round(sum(self.reserved.values()), 6),
            "fallbacks": sum("error" in r for r in self.records.values()),
        }

    def score(self, obs, label):
        model, pin, pout = MODELS[self.provider]
        body = dict(
            model=model,
            max_tokens=320,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": encode(obs)},
            ],
        )
        if self.provider == "qwen":
            body["enable_thinking"] = False
        else:
            body["thinking"] = {"type": "disabled"}
        fingerprint = digest(body)
        if self.blocked and not self.replay:
            raise RuntimeError("已有上游故障，请检查日志并创建新批次")
        if label in self.records:
            old = self.records[label]
            if old["hash"] != fingerprint:
                raise ValueError("回放输入不匹配 " + label)
            return old.get("scores") or rule(obs)
        if self.replay:
            raise ValueError("回放缺少记录 " + label)

        reserve = ((len(encode(body).encode()) + 512) * pin + 320 * pout) / 1e6
        for attempt in range(self.attempts.get(label, 0) + 1, 3):
            if len(self.reserved) >= self.limit or self.spent + reserve > self.budget:
                raise RuntimeError("预算或请求上限触发，暂停在最后完成日")
            row = dict(
                id=label,
                ticket=f"{label}:{attempt}",
                attempt=attempt,
                hash=fingerprint,
                model=model,
                yuan=reserve,
            )
            self.log(row)
            try:
                data = (
                    self.transport(body)
                    if self.transport
                    else request(self.url, self.secret, body)
                )
                if not isinstance(data, dict):
                    raise ValueError("malformed response")
                usage = data["usage"]
                counts = [usage[k] for k in ("prompt_tokens", "completion_tokens")]
                if any(type(n) is not int or n < 0 for n in counts):
                    raise ValueError("usage")
                row.update(
                    usage=usage,
                    actual=data.get("model"),
                    request_id=data.get("id"),
                    yuan=(pin * counts[0] + pout * counts[1]) / 1e6,
                )
                choice = data["choices"][0]
                row["raw"] = choice["message"]["content"]
                if choice["finish_reason"] != "stop":
                    raise ValueError("truncated")
                decoded = json.loads(row["raw"])
                if not isinstance(decoded, dict) or set(decoded) != {"scores"}:
                    raise ValueError("unknown fields")
                row["scores"] = validate(decoded["scores"], obs["plans"])
            except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
                status = getattr(exc, "code", None)
                row.update(error=type(exc).__name__, status=status)
                if status in (400, 401, 402, 403, 404, 429):
                    row["fatal"] = True
                self.log(row)
                if row.get("fatal"):
                    raise RuntimeError(f"API HTTP {status}，已停止批次") from None
                continue
            self.log(row)
            return row["scores"]
        if label not in self.records:
            raise RuntimeError("请求状态不确定，已保留额度，请检查日志")
        return rule(obs)
