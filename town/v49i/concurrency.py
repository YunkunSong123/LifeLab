"""Respect Featherless rejection waves and release only confirmed HTTP 429 holds."""

import time
from contextlib import contextmanager
from unittest.mock import patch

from .. import routes16, screen16, server
from ..v49c import transport
from ..v49c.limits import QWEN
from ..v49e import feather
from ..v49h.concurrency import ParallelPace

SETTINGS = {
    "residentLimit": 20,
    "initialAfterEightRejections": 12,
    "successesPerIncrease": 60,
    "fallbackSeconds": 5,
    "backoffCapSeconds": 300,
    "release": "new explicit Featherless Qwen HTTP 429 responses only",
    "billingSource": "https://featherless.ai/platform/serverless-inference-api",
}


class AdaptivePace(ParallelPace):
    capacity = SETTINGS["initialAfterEightRejections"]
    accepted = 0
    waves = 0
    wave_start = 0.0

    def restore(self, recent, wall, now):
        super().restore(recent, wall, now)
        if not recent:
            return
        call = server.unpack(recent[2])
        state = call.get("adaptive49i")
        if state:
            self.capacity = state["capacity"]
            self.accepted = state["accepted"]
            self.waves = state["waves"]
            self.blocked_until = self.ready = now + max(
                0, call["pace49c"]["nextAt"] - wall
            )
        elif self.recovering:
            # All eight inherited failures were the same rejected batch.
            self.failures = 1
            self.waves = 1

    def dispatched(self, now):
        super().dispatched(now)
        if self.outstanding >= self.capacity:
            # reserve_attempt waits on the existing condition. The first returning
            # worker resets readiness before recording any wall-clock timestamp.
            self.ready = float("inf")

    def received(self, model, call, now, elapsed):
        self.ready = self.blocked_until
        started = now - elapsed
        error = call.get("error")
        if error == "HTTP 429":
            self.outstanding -= 1
            self.accepted = 0
            if started >= self.wave_start:
                self.wave_start = now
                self.waves += 1
            self.capacity = max(1, self.capacity - 1)
            info = call["limit49c"]
            base = info["retryAfter"] or SETTINGS["fallbackSeconds"]
            delay = min(
                SETTINGS["backoffCapSeconds"], base * 2 ** min(self.waves - 1, 8)
            )
            if info["dimension"] in ("RPH", "TPH", "RPD", "TPD"):
                delay = max(900, delay)
            self.blocked_until = self.ready = max(
                self.blocked_until, now + delay, now + base
            )
            self.successes = 0
            self.failures = self.waves
            self.recovering = True
            call["pace49c"] = {
                "interval": 0.0,
                "successes": 0,
                "failures": self.failures,
                "recovering": True,
                "nextAt": time.time() + self.ready - now,
            }
            call["parallel49h"] = {"outstandingAfter": self.outstanding}
        else:
            super().received(model, call, now, elapsed)
            if error:
                self.accepted = 0
            elif started >= self.blocked_until:
                self.accepted += 1
                if not self.recovering:
                    self.waves = 0
                if self.accepted >= SETTINGS["successesPerIncrease"]:
                    self.capacity = min(SETTINGS["residentLimit"], self.capacity + 1)
                    self.accepted = 0
        call["adaptive49i"] = {
            "capacity": self.capacity,
            "accepted": self.accepted,
            "waves": self.waves,
        }
        if self.outstanding >= self.capacity and not self.recovering:
            self.ready = float("inf")


@contextmanager
def protocol():
    original_submit = routes16.submit
    original_charge = screen16.charge

    def submit(route, body, key):
        call = original_submit(route, body, key)
        if route["service"] == feather.SERVICE and call.get("error") == "HTTP 429":
            call["rejected49i"] = True
        return call

    def charge(route, call, exchange, reserve=routes16.estimate):
        if (
            route["service"] == feather.SERVICE
            and route["model"] == QWEN
            and call.get("rejected49i") is True
            and call.get("error") == "HTTP 429"
            and not call.get("cost")
            and not call.get("halt")
        ):
            return 0.0
        return original_charge(route, call, exchange, reserve)

    with (
        patch.object(transport, "Pace", AdaptivePace),
        patch.object(routes16, "submit", submit),
        patch.object(screen16, "charge", charge),
    ):
        yield
