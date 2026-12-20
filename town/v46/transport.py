"""Metered transport solely for the paired diagnostic. Formal routes remain direct-only."""

import http.client
import json
import ssl
import urllib.error
import urllib.request
from types import SimpleNamespace
from unittest.mock import patch

from .. import launch28, meter21, routes16, screen16

QWEN = "Qwen/Qwen3-8B"
GRANITE = routes16.GRANITE
LIMITS = {QWEN: 1024, GRANITE: 1536}
THINKING_BUDGET = 512


def arm(base, mode):
    if mode not in ("direct", "thinking") or (mode == "thinking" and base["model"] not in LIMITS):
        raise ValueError("未登记的推理组")
    return dict(
        base, thinking=mode == "thinking", input_reserve=routes16.SOCIAL_INPUT,
        max_tokens=LIMITS.get(base["model"], routes16.DIRECT_LIMIT),
    )


def payload(route, messages):
    body = routes16.payload(dict(route, thinking=False), messages)
    if route["thinking"]:
        if route["model"] == QWEN:
            body.update(enable_thinking=True, thinking_budget=THINKING_BUDGET)
        elif route["model"] == GRANITE:
            body["reasoning"] = {"enabled": True}
        else:
            raise ValueError("未登记的推理模型")
    return body


def meter_payloads():
    # Scope the experimental payload builder to the metering module in this CLI.
    return patch.object(meter21, "routes16", SimpleNamespace(
        payload=payload, estimate=routes16.estimate,
    ))


def audit(route, call):
    if not route["thinking"]:
        screen16.audit_call(route, call, input_limit=route["input_reserve"])
        return
    # Preserve endpoint, input, billing and failure checks. The direct-only
    # reasoning guard is inapplicable to the two designated treatment arms.
    treatment = dict(route)
    output_limit = treatment.pop("max_tokens")
    screen16.audit_call(treatment, call, input_limit=route["input_reserve"])
    if call.get("error"):
        return
    if route["model"] == QWEN:
        output_limit += THINKING_BUDGET
    if call["output"] > output_limit:
        raise ValueError("超出推理组输出预留")


class Meter(launch28.ReliableMeter):
    def route_for(self, key, model, messages):
        mode = key.split("/net/")[0].rsplit("/", 1)[-1]
        return arm(self.routes[model], mode)

    def result(self, route, call):
        try:
            audit(route, call)
        except ValueError as exc:
            self.fail(str(exc))
        if call.get("error"):
            raise ConnectionError(call["error"])
        if call.get("refusal") or call.get("finish") == "length":
            return None
        return call.get("raw")


def post(route, body, key):
    if body != payload(route, body["messages"]) or route["model"] not in LIMITS:
        raise ValueError("配对载荷不符")
    request = urllib.request.Request(
        routes16.SERVICES[route["service"]][0],
        json.dumps(body, ensure_ascii=False).encode("utf8"),
        {"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.build_opener(routes16.NoRedirect()).open(
            request, timeout=routes16.TIMEOUT
        ) as response:
            # Save counters and the public answer only. Never persist provider reasoning.
            return routes16.normalize(route, json.load(response))
    except urllib.error.HTTPError as exc:
        exc.close()
        return {"error": f"HTTP {exc.code}", "halt": exc.code not in routes16.RETRY_HTTP}
    except (http.client.IncompleteRead, http.client.BadStatusLine, OSError) as exc:
        if isinstance(getattr(exc, "reason", exc), ssl.SSLCertVerificationError):
            return {"error": "SSLCertVerificationError", "halt": True}
        return {"error": type(exc).__name__}
    except http.client.HTTPException as exc:
        return {"error": type(exc).__name__, "halt": True}
    except (IndexError, KeyError, ValueError, AttributeError, TypeError):
        return {"error": "响应结构或供应商不符", "halt": True}


def sender(plan):
    keys = routes16.credentials({r["service"] for r in plan["models"]})
    approved = {r["model"]: r for r in plan["models"]}

    def submit(route, body):
        mode = "thinking" if route["thinking"] else "direct"
        if route != arm(approved[route["model"]], mode):
            raise ValueError("非本次登记的端点或参数")
        key = keys[route["service"]]
        if route["model"] in LIMITS:
            return post(route, body, key)
        return routes16.submit(route, body, key)

    return submit
