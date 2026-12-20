"""Keep the historical assignment ID while validating the exact GLM wire identity."""

import json
import urllib.request
from contextlib import contextmanager
from decimal import Decimal
from unittest.mock import patch

from .. import launch27, routes16, screen16
from ..v49c import transport
from ..v49e import feather

GLM = launch27.GLM
WIRE = "zai-org/GLM-4-9B-0414"
MODEL_URL = feather.ORIGIN + "/v1/models/" + WIRE
PRICES = {"input": 0.4312, "output": 1.12}


def catalog():
    with urllib.request.build_opener(routes16.NoRedirect()).open(
        MODEL_URL, timeout=15
    ) as result:
        row = json.load(result)
    prices = row["pricing"]
    if (
        row["id"] != WIRE
        or row["status"] != "active"
        or row["context_length"] < 32768
        or row["concurrency_cost"] != 1
        or float(prices["request"]) != 0
        or Decimal(str(prices["prompt"])) * 1_000_000 != Decimal(str(PRICES["input"]))
        or Decimal(str(prices["completion"])) * 1_000_000
        != Decimal(str(PRICES["output"]))
    ):
        raise ValueError("GLM 型号、容量或单价与登记不符")
    return {"model": WIRE, "context": row["context_length"], "prices": PRICES}


def paid(route):
    if route["model"] != GLM or route["thinking"] is not False:
        raise ValueError("仅允许已登记的 GLM 直接回答")
    return dict(
        route,
        service=feather.SERVICE,
        provider=feather.PROVIDER,
        currency="USD",
        **PRICES,
    )


def active(route):
    return route["model"] == GLM and route["service"] == feather.SERVICE


@contextmanager
def wire():
    # Installed after the Qwen transport. Reuse its provider, billing and
    # response checks, with the GLM name used by Featherless on the wire.
    original_body = routes16.payload
    original_normalize = routes16.normalize
    original_audit = screen16.audit_call

    def build(route, messages):
        if not active(route):
            return original_body(route, messages)
        if route != paid(route):
            raise ValueError("GLM 价格或供应商变化")
        body = original_body(dict(route, service="SiliconFlow", model=WIRE), messages)
        body.pop("enable_thinking")
        return body

    def normalize(route, answer):
        if not active(route):
            return original_normalize(route, answer)
        call = original_normalize(dict(route, model=WIRE), answer)
        return dict(call, wireModel49j=call["model"], model=GLM)

    def audit(route, call, **kwargs):
        if active(route) and not call.get("error") and call.get("wireModel49j") != WIRE:
            raise ValueError("GLM 返回型号无法核验")
        return original_audit(route, call, **kwargs)

    with (
        patch.object(routes16, "payload", build),
        patch.object(routes16, "normalize", normalize),
        patch.object(screen16, "audit_call", audit),
    ):
        yield


@contextmanager
def routing(boundary):
    original = transport.PacedMeter.route_for
    original_charge = screen16.charge

    def select(meter, key, model, messages):
        route = original(meter, key, model, messages)
        if model != GLM:
            return route
        seed, day, _ = key.split("/", 2)
        if int(day) <= boundary["closedDays"][seed]:
            legacy = dict(
                route, service="SiliconFlow", input=0, output=0, currency="CNY"
            )
            legacy.pop("provider", None)
            return legacy
        return paid(route)

    def charge(route, call, exchange, reserve=routes16.estimate):
        if (
            active(route)
            and call.get("rejected49i") is True
            and call.get("error") == "HTTP 429"
            and not call.get("cost")
            and not call.get("halt")
        ):
            return 0.0
        return original_charge(route, call, exchange, reserve)

    with (
        wire(),
        patch.object(transport.PacedMeter, "route_for", select),
        patch.object(screen16, "charge", charge),
    ):
        yield
