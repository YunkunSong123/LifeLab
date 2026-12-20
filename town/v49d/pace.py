"""Bound voluntary Qwen spacing only. All provider backoff stays in 0.49c."""

import time

from ..v49c.limits import QWEN, SCHEDULE, Pace

RECOVERY = {
    "model": QWEN,
    "maximumSuccessSpacing": 65.0,
    "maximumSecondsPerUnit": 36.0,
    "secondsThreshold": 8.0,
    "slowSuccesses": 2,
    "fastSuccesses": 3,
    "decreaseFactor": 0.75,
    "preservePendingDeadlines": True,
}


class QwenPace(Pace):
    @classmethod
    def for_model(cls, model):
        if model != QWEN:
            return Pace.for_model(model)
        return super().for_model(model)

    def restore(self, recent, wall, now):
        super().restore(recent, wall, now)
        # Keep the last committed deadline, including a pending Retry-After.
        self.interval = min(self.interval, RECOVERY["maximumSecondsPerUnit"])

    def succeeded(self):
        self.failures = 0
        self.successes += 1
        slow = self.interval >= RECOVERY["secondsThreshold"]
        target = RECOVERY["slowSuccesses" if slow else "fastSuccesses"]
        if self.successes >= target:
            self.interval = max(self.minimum, round(self.interval * RECOVERY["decreaseFactor"], 3))
            self.successes = 0
            self.recovering = False

    def received(self, model, call, now, elapsed):
        super().received(model, call, now, elapsed)
        self.interval = min(self.interval, RECOVERY["maximumSecondsPerUnit"])
        state = call["pace49c"]
        state["interval"] = self.interval
        if call.get("error"):
            return
        # Qwen has one in-flight request. Only its own voluntary deadline can
        # change here. Bound the *final* delay after weighting by actual usage.
        units = max(1, (call["input"] + call["output"]) / SCHEDULE["qwenTokensPerInterval"])
        spacing = min(RECOVERY["maximumSuccessSpacing"], self.interval * units)
        self.ready = max(self.blocked_until, now - elapsed + spacing)
        state["nextAt"] = time.time() + max(0, self.ready - now)
        state["successSpacing"] = spacing
