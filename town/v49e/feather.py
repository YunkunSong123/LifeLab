"""Featherless Qwen transport. No automatic substitution or cross-service credentials."""

import json
import math
import urllib.error
import urllib.request
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from unittest.mock import patch

from .. import meter21, routes16
from ..v49c.limits import QWEN

SERVICE = "Featherless"
PROVIDER = "featherless/fp8"
ORIGIN = "https://api.featherless.ai"
ENDPOINT = ORIGIN + "/v1/chat/completions"
KEY_NAME = "FEATHERLESS_API_KEY"
PRICES = {"input": 0.117, "output": 0.455}
MODEL_PATH = "/v1/models/" + QWEN
PLAN_PATH = "/v1/plan"


def route_for(original):
    if original["model"] != QWEN or original["thinking"] is not False:
        raise ValueError("仅允许登记的 Qwen3-8B 直接回答")
    return dict(original, service=SERVICE, currency="USD", provider=PROVIDER, **PRICES)


def endpoint():
    # Legacy admission hashes the entire service list. Only expose the new
    # connection during live transport, never when regenerating old requests.
    return patch.dict(routes16.SERVICES, {SERVICE: (ENDPOINT, KEY_NAME)})


def key():
    with endpoint():
        token = routes16.credentials({SERVICE})[SERVICE]
    # Keep the already configured credentials strictly isolated from this host.
    for other in ("OpenRouter", "SiliconFlow"):
        try:
            existing = routes16.credentials({other})[other]
        except ValueError:
            continue
        if token == existing:
            raise ValueError("Featherless 需要独立的 API 密钥")
    return token


def metadata(path, token=None):
    if path not in (MODEL_PATH, PLAN_PATH) or (path == PLAN_PATH) != bool(token):
        raise ValueError("模型目录公开查询，密钥只可用于本服务的账户请求")
    headers = {"Authorization": "Bearer " + token} if token else {}
    request = urllib.request.Request(ORIGIN + path, headers=headers)
    try:
        with urllib.request.build_opener(routes16.NoRedirect()).open(
            request, timeout=15
        ) as res:
            data = json.load(res)
    except urllib.error.HTTPError as exc:
        exc.close()
        raise ValueError(f"Featherless 查询失败，HTTP {exc.code}") from None
    except (ValueError, OSError):
        raise ValueError("Featherless 查询失败，未发送推理请求") from None
    if not isinstance(data, dict):
        raise TypeError("Featherless 元数据格式异常")
    return data


def catalog():
    model = metadata(MODEL_PATH)
    prices = model.get("pricing") or {}
    if (
        model.get("id") != QWEN
        or model.get("status") != "active"
        or model.get("context_length", 0) < 32768
        or any(prices.get(k) != v for k, v in PRICES.items())
        or float(prices.get("request", 0)) != 0
    ):
        raise ValueError("Featherless 型号、状态、上下文或价格与登记不符")
    return {"id": QWEN, "context": model["context_length"], "usdPerMillion": PRICES}


def account(token):
    plan = metadata(PLAN_PATH, token)
    if (
        plan.get("id") != "feather_request_pricing"
        or plan.get("api_access") is not True
    ):
        raise ValueError("需要支持 API 自动调用的 Featherless Pay-As-You-Go 账户")
    if (plan.get("max_context_length") or 32768) < 32768 or (
        plan.get("max_model_size") is not None and plan["max_model_size"] < 8
    ):
        raise ValueError("Featherless 账户限制无法支持该模型")
    try:
        balance = Decimal(str(plan["credits"]))
    except (KeyError, InvalidOperation):
        raise ValueError("无法核对 Featherless 账户可用额度") from None
    if not balance.is_finite() or balance <= 0:
        raise ValueError("Featherless 账户没有可用额度")
    return balance


@contextmanager
def protocol():
    """Keep the original body validation, response audit, timeout and redirect guards."""
    payload = routes16.payload
    normalize = routes16.normalize
    credentials = routes16.credentials

    def build(route, messages):
        if route["service"] != SERVICE:
            return payload(route, messages)
        if route != route_for(route):
            raise ValueError("Featherless 路由价格或供应商异常")
        body = payload(dict(route, service="SiliconFlow"), messages)
        body["chat_template_kwargs"] = {"enable_thinking": body.pop("enable_thinking")}
        return body

    def validate(route, answer):
        if route["service"] != SERVICE:
            return normalize(route, answer)
        if answer.get("provider") not in (None, SERVICE):
            raise ValueError("Featherless 返回了其他供应商")
        if len(answer["choices"]) != 1:
            raise ValueError("需要单一模型回答")
        call = normalize(route, answer)
        cost = call["cost"]
        if cost is None or not math.isfinite(cost):
            raise ValueError("需要按量计费的 usage.cost 记录")
        call["provider"] = SERVICE
        # usage.cost can include prompt overhead outside prompt_tokens. Keep
        # the server charge and the nominal calculation for independent audits.
        call["nominalCostUSD"] = routes16.estimate(route, 1, call["input"], call["output"])
        if cost > meter21.reserve(route, 1) + 1e-8:
            raise ValueError("Featherless 计费超过单次预留")
        return call

    def isolated_keys(services):
        values = credentials(services)
        if SERVICE in values and values[SERVICE] in {
            value for name, value in values.items() if name != SERVICE
        }:
            raise ValueError("Featherless 密钥不能与其他服务共用")
        return values

    with (
        patch.dict(routes16.PROVIDERS, {PROVIDER: SERVICE}),
        patch.object(routes16, "payload", build),
        patch.object(routes16, "normalize", validate),
        patch.object(routes16, "credentials", isolated_keys),
    ):
        yield
