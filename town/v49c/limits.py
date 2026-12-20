"""Use only allow-listed rate-limit information. Never retain HTTP bodies or headers."""

import http.client
import json
import math
import re
import time
from contextvars import ContextVar
from dataclasses import dataclass
from email.utils import parsedate_to_datetime

from .. import launch27, routes16, server

QWEN = "Qwen/Qwen3-8B"
SCHEDULE = {
    "workers": {QWEN: 1, launch27.GLM: 3, "other": 4},
    "qwenInitialSeconds": 2.0,
    "qwenMinimumSeconds": 1.0,
    "qwenTokensPerInterval": 2000,
    "successesPerIncrease": 6,
    "cooldownSeconds": 65,
    "maximumBackoffSeconds": 300,
    "honorRetryAfter": True,
    "retryScope": "model, same payload, separate physical receipts",
}
DETAILS = ContextVar("rate_limit_details", default=None)


def retry_after(value):
    if not value:
        return 0
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(value).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError, OSError):
            return 0
    return math.ceil(seconds) if math.isfinite(seconds) and seconds > 0 else 0


class ObserveLimits(routes16.NoRedirect):
    """Read a bounded 429 error before urllib's default handler raises HTTPError."""

    def http_error_429(self, request, response, code, message, headers):
        details = DETAILS.get()
        if details is None:
            return
        details["retryAfter"] = retry_after(headers.get("Retry-After"))
        try:
            data = json.loads(response.read(8192))
            if not isinstance(data, dict):
                return
            error = data.get("error", data)
            if type(data.get("code")) is int:
                details["code"] = data["code"]
            reason = error.get("message") if isinstance(error, dict) else error
            if isinstance(reason, str):
                match = re.search(
                    r"\b(RPM|RPH|RPD|TPM|TPH|TPD|IPM|IPD)\b",
                    reason,
                    re.IGNORECASE | re.ASCII,
                )
                if match:
                    details["dimension"] = match[1].upper()
        except (ValueError, OSError, RecursionError, http.client.HTTPException):
            pass
        # Return control to urllib. The original submitter still handles the error.


@dataclass
class Pace:
    minimum: float
    interval: float
    ready: float = 0.0
    blocked_until: float = 0.0
    outstanding: int = 0
    failures: int = 0
    successes: int = 0
    recovering: bool = False

    @classmethod
    def for_model(cls, model):
        if model == QWEN:
            return cls(SCHEDULE["qwenMinimumSeconds"], SCHEDULE["qwenInitialSeconds"])
        minimum = launch27.GLM_INTERVAL if model == launch27.GLM else 0.18
        return cls(minimum, minimum)

    def restore(self, recent, wall, now):
        if not recent:
            return
        started, elapsed, blob = recent
        if not blob:
            raise ValueError("未取得上次传输回执")
        call = server.unpack(blob)
        state = call.get("pace49c")
        if state:
            self.interval = state["interval"]
            self.failures = state["failures"]
            self.successes = state["successes"]
            self.recovering = state["recovering"]
            due = state["nextAt"]
        elif call.get("error") == "HTTP 429":
            due = started + elapsed + SCHEDULE["cooldownSeconds"]
            self.recovering = True
        else:
            return
        self.ready = now + max(0, due - wall)

    def dispatched(self, now):
        self.outstanding += 1
        self.ready = now + self.interval

    def record_failure(self, error, started):
        self.failures += 1
        if error == "HTTP 429":
            self.interval = min(120.0, max(2.0, 2 * self.interval))

    def received(self, model, call, now, elapsed):
        self.outstanding -= 1
        error = call.get("error")
        if error:
            self.record_failure(error, now - elapsed)
            self.successes = 0
            self.recovering = True
            factor = 2 ** min(self.failures - 1, 8)
            if error == "HTTP 429":
                info = call["limit49c"]
                delay = min(
                    SCHEDULE["maximumBackoffSeconds"],
                    SCHEDULE["cooldownSeconds"] * factor,
                )
                delay = max(delay, info["retryAfter"])
                # A long-window quota cannot be repaired by sub-minute retries.
                if info["dimension"] in ("RPH", "TPH", "RPD", "TPD"):
                    delay = max(delay, 900)
            else:
                delay = min(SCHEDULE["maximumBackoffSeconds"], 2 * factor)
            self.blocked_until = max(self.blocked_until, now + delay)
            self.ready = max(self.ready, self.blocked_until)
        elif now - elapsed >= self.blocked_until:
            # A success already in flight at the time of a 429 cannot lift its cooldown.
            self.succeeded()
        if model == QWEN and not error:
            # Smooth the next send using actual usage, without changing the request.
            tokens = call["input"] + call["output"]
            units = max(1, tokens / SCHEDULE["qwenTokensPerInterval"])
            self.ready = max(self.ready, now - elapsed + self.interval * units)
        call["pace49c"] = {
            "interval": self.interval,
            "recovering": self.recovering,
            "successes": self.successes,
            "failures": self.failures,
            "nextAt": time.time() + max(0, self.ready - now),
        }

    def succeeded(self):
        self.failures = 0
        self.successes += 1
        if self.successes >= SCHEDULE["successesPerIncrease"]:
            self.interval = max(self.minimum, round(self.interval * 0.75, 3))
            self.successes = 0
            self.recovering = False
