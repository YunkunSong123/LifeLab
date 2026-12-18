"""One isolated prompt per case. The inference callable never receives an answer key."""

import argparse
import json
import random
import time
import urllib.request
from pathlib import Path

from .bank15 import GROUPS, LETTERS, SEED, bank, survey
from .local14 import ADDRESS, MODEL
from .policy import fingerprint, validate

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runs" / "audit15"
MODES = ("标准", "精简")
OPTIONS = dict(num_ctx=2048, num_predict=40, num_thread=3, temperature=0.4)


def tasks(cases=None, seed=SEED, prompts=None, contexts=None):
    cases = bank() if cases is None else cases
    jobs = []
    for mode in MODES:
        for r in cases:
            text = (
                r["question"]
                + "\n"
                + "\n".join(
                    f"{k}. {v}" for k, v in zip(LETTERS, r["options"], strict=True)
                )
            )
            prompt = (
                "你是青禾镇的一位居民。只根据题中条件选一个答案。客观题按事实判断，自由选择按自己的偏好。仅返回JSON对象，只有pick一个字段，值为所选选项的大写字母。"
                if mode == "标准"
                else "单选。只返回JSON，pick填选项大写字母。"
            )
            if prompts is not None:
                prompt = prompts[mode]
            job = dict(
                key=mode + r["id"],
                mode=mode,
                case=r["id"],
                kind="main",
                messages=[
                    dict(role="system", content=prompt),
                    dict(role="user", content=text),
                ],
                seed=seed + GROUPS.index(r["group"]) * 20 + r["pair"],
            )
            jobs.append(job)
            if r["group"] == GROUPS[-1] and not r["variant"]:
                jobs.append(dict(job, kind="repeat", key=job["key"] + "复测"))
    for i in range(10):
        job = ["厨师", "护工", "木工", "教师", "园丁"][i % 5]
        activity = ["在家阅读", "和朋友散步"][i // 5]
        context = (
            contexts[i] if contexts else f"你在青禾镇当{job}，下班后常{activity}。"
        )
        for b in range(2):
            jobs.append(
                dict(
                    key=f"自评{i}-{b}",
                    case=str(i),
                    kind="profile",
                    mode="附加",
                    seed=seed + 100 + i,
                    messages=[
                        dict(
                            role="system",
                            content="只回复JSON对象，填写时仅用profile字段，跳过时返回空对象{}。",
                        ),
                        dict(
                            role="user",
                            content=context + "请自评。" + survey(),
                        ),
                    ],
                )
            )
    random.Random(seed).shuffle(jobs)
    return jobs


def no_duplicate(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("重复字段")
    return result


def parse(raw, kind):
    try:
        obj = json.loads(
            raw, object_pairs_hook=no_duplicate, parse_constant=reject_constant
        )
    except (ValueError, TypeError, RecursionError):
        return False, None
    if type(obj) is not dict:
        return False, None
    if kind == "profile":
        if not obj:
            return True, "跳过"
        v = obj.get("profile")
        if (
            set(obj) == {"profile"}
            and type(v) is list
            and len(v) == 9
            and all(type(n) is int and 1 <= n <= 5 for n in v)
        ):
            return True, v
        return True, None
    if set(obj) != {"pick"}:
        return True, None
    try:
        return True, validate(raw, dict.fromkeys(LETTERS))[0]
    except ValueError:
        return True, None


def reject_constant(value):
    raise ValueError(value)


class Ollama:
    def __init__(self, model):
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.model = model
        with self.http.open(ADDRESS + "/api/tags", timeout=5) as res:
            models = {m["name"]: m["digest"] for m in json.load(res)["models"]}
        if model not in models or "cloud" in model.lower():
            raise ValueError("请使用已安装的本地对话模型")
        self.digest = models[model]

    def __call__(self, messages, seed):
        payload = dict(
            messages=messages,
            model=self.model,
            stream=False,
            format="json",
            options=dict(OPTIONS, seed=seed),
            keep_alive="3m",
        )
        req = urllib.request.Request(
            ADDRESS + "/api/chat",
            data=json.dumps(payload, ensure_ascii=False).encode(),
            headers={"Content-Type": "application/json"},
        )
        with self.http.open(req, timeout=90) as res:
            answer = json.load(res)
        return dict(
            raw=answer["message"]["content"],
            input=answer.get("prompt_eval_count"),
            output=answer.get("eval_count"),
            finish=answer.get("done_reason"),
        )


def attempt(job, transport):
    calls = []
    for retry in range(2):
        start = time.monotonic()
        try:
            response = transport(job["messages"], job["seed"] + retry * 1000)
        except (OSError, TimeoutError) as exc:
            response = {"error": type(exc).__name__}
        calls.append(dict(response, seconds=round(time.monotonic() - start, 3)))
        if parse(response.get("raw"), job["kind"])[1] is not None:
            break
    return dict(key=job["key"], hash=fingerprint(job), calls=calls)


def run(folder, transport, model, digest):
    jobs = tasks()
    folder.mkdir(parents=True, exist_ok=True)
    stamp = dict(
        model=model,
        digest=digest,
        seed=SEED,
        bank=fingerprint(bank()),
        tasks=fingerprint(jobs),
        options=OPTIONS,
        protocol=fingerprint((ROOT / "protocol15.md").read_text("utf8")),
    )
    meta = folder / "meta.json"
    log = folder / "responses.jsonl"
    if meta.exists():
        if json.loads(meta.read_text("utf8")) != stamp:
            raise ValueError("题库、配置或模型变动，请另建目录")
    elif log.exists():
        raise ValueError("已有无来源记录")
    else:
        meta.write_text(json.dumps(stamp, ensure_ascii=False, indent=2), "utf8")
    lines = log.read_text("utf8").splitlines() if log.exists() else []
    for job, line in zip(jobs, lines):
        if json.loads(line)["hash"] != fingerprint(job):
            raise ValueError("续跑记录不匹配")
    if len(lines) > len(jobs):
        raise ValueError("多余记录")
    with log.open("a", encoding="utf8") as file:
        for n, job in enumerate(jobs[len(lines) :], len(lines) + 1):
            record = attempt(job, transport)
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
            file.flush()
            if n % 25 == 0 or n == len(jobs):
                print(n, len(jobs), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    local = Ollama(args.model)
    run(args.out, local, local.model, local.digest)
