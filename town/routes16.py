"""Opt-in transport for the five screened endpoints. No I/O at import time."""

import http.client
import json
import math
import os
import ssl
import urllib.error
import urllib.request

from .screen15 import ROOT

SERVICES = {
    "SiliconFlow": (
        "https://api.siliconflow.cn/v1/chat/completions",
        "SILICONFLOW_API_KEY",
    ),
    "OpenRouter": (
        "https://openrouter.ai/api/v1/chat/completions",
        "OPENROUTER_API_KEY",
    ),
}
PROVIDERS = {
    "coreweave/bf16": "CoreWeave",
    "mistral/zdr": "Mistral",
    "deepinfra/fp8": "DeepInfra",
}
INPUT_ALLOWANCE = 1600
TIMEOUT = 90
DIRECT_LIMIT = 256
RETRY_HTTP = {408, 425, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524}
GRANITE = "ibm-granite/granite-4.2-8b"
R1 = "deepseek-ai/DeepSeek-R1-0528-Qwen3-8B"


def direct_plan():
    plan = json.loads((ROOT / "plan" / "api8b.json").read_text("utf8"))
    routes = plan["models"]
    if (
        plan.get("mode") != "direct"
        or len({r["model"] for r in routes}) != 5
        or len(routes) != 5
    ):
        raise ValueError("直接回答实验需要五个独立模型")
    for route in routes:
        if route["thinking"] is not False or route["max_tokens"] != DIRECT_LIMIT:
            raise ValueError("直接回答实验禁止开启推理或改变输出上限")
        if route["model"] == R1 and not route.get("require_zero_receipt"):
            raise ValueError("R1 需要明确的零推理计数")
    return plan


def audit_direct(route, call):
    if (
        call.get("thinking_observed")
        or call.get("reasoning_tokens")
        or call.get("redacted")
    ):
        raise ValueError("直接回答模式检测到推理，暂停实验")
    if route["max_tokens"] is not None and call["output"] > route["max_tokens"]:
        raise ValueError("直接回答输出超过上限，暂停实验")
    if route.get("require_zero_receipt"):
        count = call.get("reasoning_tokens")
        if type(count) is not int or count != 0:
            raise ValueError("R1 未明确回报零推理词元，暂停实验")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def credentials(services):
    names = {SERVICES[s][1] for s in services}
    values = {name: os.environ.get(name, "").strip() for name in names}
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text("utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            name = name.strip()
            if name in names and not values[name]:
                values[name] = value.strip().strip("'").strip('"')
    missing = [
        name
        for name, val in values.items()
        if not val or not val.isascii() or any(c.isspace() for c in val)
    ]
    if missing:
        raise ValueError("未设置有效的 " + "、".join(sorted(missing)))
    return {s: values[SERVICES[s][1]] for s in services}


def payload(route, messages):
    body = {
        "model": route["model"],
        "messages": messages,
        "stream": False,
        "temperature": 0.4,
        "max_tokens": route.get("max_tokens", 128),
        "response_format": {"type": "json_object"},
    }
    if body["max_tokens"] is None:
        del body["max_tokens"]
    if route["service"] == "SiliconFlow":
        if not route["thinking"]:
            body["enable_thinking"] = False
        else:
            # Historical 0.16/0.17 request fingerprints only.
            if route["model"] == "Qwen/Qwen3-8B":
                body["enable_thinking"] = True
            body["thinking_budget"] = 256
    else:
        body["provider"] = {
            "only": [route["provider"]],
            "allow_fallbacks": False,
            "require_parameters": True,
            "max_price": {"prompt": route["input"], "completion": route["output"]},
        }
        if route["thinking"]:
            body.update(reasoning={"enabled": True}, max_tokens=384)
        elif route["model"] == GRANITE:
            body["reasoning"] = {"effort": "none"}
    return body


SOCIAL_RESERVE = 131072
SOCIAL_INPUT = 8192


def estimate(route, exchange, inputs=INPUT_ALLOWANCE, outputs=None):
    if outputs is None:
        outputs = route.get("max_tokens", 384 if route["thinking"] else 128)
        if outputs is None:
            outputs = SOCIAL_RESERVE
    factor = exchange if route["currency"] == "USD" else 1
    return factor * (inputs * route["input"] + outputs * route["output"]) / 1_000_000


def normalize(route, answer):
    if answer.get("model") != route["model"]:
        raise ValueError("响应模型与冻结配置不符")
    router = route["service"] == "OpenRouter"
    if router and answer.get("provider") != PROVIDERS[route["provider"]]:
        raise ValueError("响应供应商不符")
    choice = answer["choices"][0]
    msg = choice["message"]
    usage = answer["usage"]
    inputs, outputs = usage["prompt_tokens"], usage["completion_tokens"]
    if any(type(n) is not int or n < 0 for n in (inputs, outputs)):
        raise ValueError("词元统计错误")
    cost = usage.get("cost")
    if cost is not None and (
        type(cost) not in (float, int) or not math.isfinite(cost) or cost < 0
    ):
        raise ValueError("计费字段错误")
    details = usage.get("completion_tokens_details") or {}
    reasoning = details.get("reasoning_tokens", usage.get("reasoning_tokens"))
    seen = bool(
        reasoning
        or usage.get("reasoning_tokens")
        or msg.get("reasoning")
        or msg.get("reasoning_content")
        or msg.get("reasoning_details")
    )
    raw = msg.get("content")
    # Do not copy provider reasoning fields or hidden scratch work into the log.
    hidden = isinstance(raw, str) and any(
        marker in raw.lower()
        for marker in ("<think>", "</think>", "<thinking>", "</thinking>")
    )
    return {
        "model": answer["model"],
        "provider": answer.get("provider") if router else "SiliconFlow",
        "raw": raw if isinstance(raw, str) and not hidden else None,
        "input": inputs,
        "output": outputs,
        "finish": choice.get("finish_reason"),
        "cost": cost,
        "reasoning_tokens": reasoning,
        "thinking_observed": seen or hidden,
        "redacted": hidden,
        "refusal": bool(msg.get("refusal")),
    }


def request(route, messages, key):
    return submit(route, payload(route, messages), key)


def submit(route, body, key):
    from . import social30
    from .letters29 import INSTRUCTION, SOCIAL_TOKENS

    if not body.get("messages") or "max_tokens" not in route:
        raise ValueError("仅可发送冻结的直接回答请求")
    system = body["messages"][0]["content"]
    limit = SOCIAL_TOKENS if INSTRUCTION in system else DIRECT_LIMIT
    if social30.INSTRUCTION in system:
        limit = None
    if (
        route["thinking"] is not False
        or route.get("max_tokens") != limit
        or body != payload(route, body["messages"])
    ):
        raise ValueError("仅可发送冻结的直接回答请求")
    url = SERVICES[route["service"]][0]
    req = urllib.request.Request(
        url,
        json.dumps(body, ensure_ascii=False).encode(),
        {"Content-Type": "application/json", "Authorization": "Bearer " + key},
    )
    try:
        with urllib.request.build_opener(NoRedirect()).open(
            req, timeout=TIMEOUT
        ) as response:
            return normalize(route, json.load(response))
    except urllib.error.HTTPError as err:
        err.close()
        return {"error": f"HTTP {err.code}", "halt": err.code not in RETRY_HTTP}
    except (http.client.IncompleteRead, http.client.BadStatusLine, OSError) as err:
        # A known read failure gets its own metered receipt. Do not log partial
        # response bytes, and never treat a certificate failure as an outage.
        if isinstance(getattr(err, "reason", err), ssl.SSLCertVerificationError):
            return {"error": "SSLCertVerificationError", "halt": True}
        return {"error": type(err).__name__}
    except http.client.HTTPException as err:
        return {"error": type(err).__name__, "halt": True}
    except (IndexError, KeyError, TypeError, ValueError, AttributeError):
        return {"error": "模型、供应商或响应结构未通过核验", "halt": True}
