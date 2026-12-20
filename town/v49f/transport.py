"""Apply the registered output policy by simulated day, including during replay."""

import http.client
import json
import ssl
import urllib.error
import urllib.request
from contextlib import contextmanager, nullcontext
from unittest.mock import patch

from .. import engine, policy, routes16
from ..v49c import transport


def effective(spec, seed, day):
    return int(day) >= spec["continuation49f"]["firstDay"][str(seed)]


def text_only(raw, message_words):
    return isinstance(raw, str)


def response_check(spec, seed, day):
    if effective(spec, seed, day):
        return patch.object(policy, "valid_size", text_only)
    return nullcontext()


def post(route, body, key):
    # The frozen routes16.submit rejects uncapped structured requests. Preserve
    # its HTTP, redirect, rate-limit and response guards after validating below.
    url = routes16.SERVICES[route["service"]][0]
    req = urllib.request.Request(
        url,
        json.dumps(body, ensure_ascii=False).encode(),
        {"Content-Type": "application/json", "Authorization": "Bearer " + key},
    )
    try:
        with urllib.request.build_opener(routes16.NoRedirect()).open(
            req, timeout=routes16.TIMEOUT
        ) as response:
            return routes16.normalize(route, json.load(response))
    except urllib.error.HTTPError as err:
        err.close()
        return {
            "error": f"HTTP {err.code}",
            "halt": err.code not in routes16.RETRY_HTTP,
        }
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


@contextmanager
def protocol(spec):
    base_route = transport.PacedMeter.route_for
    legacy_submit = routes16.submit
    original_advance = engine.advance
    approved = {
        r["model"]: dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in spec["models"]
    }

    def choose(meter, key, model, messages):
        seed, day, _ = key.split("/", 2)
        route = base_route(meter, key, model, messages)
        if effective(spec, seed, day):
            return dict(route, max_tokens=None)
        # Both the replay plan and the live plan must rebuild the same old body.
        return dict(route, max_tokens=routes16.DIRECT_LIMIT)

    def send(route, body, key):
        if route["max_tokens"] is not None:
            return legacy_submit(route, body, key)
        if (
            route != approved.get(route["model"])
            or route["thinking"] is not False
            or not body.get("messages")
            or "max_tokens" in body
            or "max_completion_tokens" in body
            or body != routes16.payload(route, body["messages"])
        ):
            raise ValueError("请求与本轮登记的直接回答参数不符")
        call = post(route, body, key)
        call["output49f"] = "provider-default"
        return call

    def advance(world, *args, **kwargs):
        # A single advance owns all decision workers until the day is settled.
        with response_check(spec, world["seed"], world["day"] + 1):
            return original_advance(world, *args, **kwargs)

    with (
        patch.object(transport.PacedMeter, "route_for", choose),
        patch.object(routes16, "submit", send),
        patch.object(engine, "advance", advance),
    ):
        yield
