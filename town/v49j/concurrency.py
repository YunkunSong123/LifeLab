"""Full resident fan-out with independent recovery for each model."""

import time
from collections import Counter
from contextlib import contextmanager
from unittest.mock import patch

from .. import server
from ..v49c import transport
from ..v49c.limits import QWEN, Pace
from ..v49h.concurrency import schedule
from ..v49i.concurrency import AdaptivePace
from . import glm


def configure(spec):
    models = [
        route["model"] for route in spec["models"] if route["service"] == "OpenRouter"
    ]
    if len(set(models)) != 3:
        raise ValueError("OpenRouter 登记模型与预期不符")
    counts = [Counter(assignments) for assignments in spec["assignments"].values()]
    workers = {model: max(group[model] for group in counts) for model in models}
    spec["router49j"] = {
        "workers": workers,
        "spacingSeconds": 0,
        "applyTo": "new calls only",
    }
    spec["minimumInterval"].update({model: 0.0 for model in models})
    spec["transport49c"]["workers"].update(workers)
    spec["transport49c"]["workers"][glm.GLM] = max(group[glm.GLM] for group in counts)
    spec["minimumInterval"][glm.GLM] = 0.0
    spec["parallel49h"].update(schedule(spec))
    if spec["parallel49h"]["pool"] != 100 or any(
        spec["parallel49h"]["workers"][r["model"]] != 20 for r in spec["models"]
    ):
        raise ValueError("正式分组应为各模型 20 人")


class FeatherPace(AdaptivePace):
    capacity = 20

    def restore(self, recent, wall, now):
        if recent:
            call = server.unpack(recent[2])
            if call.get("provider") == "SiliconFlow":
                return
        super().restore(recent, wall, now)
        if recent and "feather49j" not in call and not self.recovering:
            self.capacity = 20
            self.accepted = 0

    def received(self, model, call, now, elapsed):
        super().received(model, call, now, elapsed)
        call["feather49j"] = {"capacity": self.capacity}


class RouterPace(Pace):
    def restore(self, recent, wall, now):
        super().restore(recent, wall, now)
        if self.recovering:
            self.blocked_until = self.ready
        else:
            self.interval = self.ready = 0.0

    def record_failure(self, error, started):
        # Requests already in flight share one failure count and one spacing
        # increase. The base class still honors every Retry-After deadline.
        if self.recovering and started < self.blocked_until:
            if error == "HTTP 429":
                # A network error may have arrived before the first 429.
                self.interval = max(2.0, self.interval)
            return
        super().record_failure(error, started)

    def received(self, model, call, now, elapsed):
        super().received(model, call, now, elapsed)
        if not self.recovering:
            self.interval = 0.0
            self.ready = self.blocked_until
            call["pace49c"].update(interval=0.0, nextAt=time.time())
        call["router49j"] = {"outstandingAfter": self.outstanding}


@contextmanager
def protocol(config):
    class Dispatch:
        @staticmethod
        def for_model(model):
            if model in config["workers"]:
                return RouterPace(0.0, 0.0)
            if model in (glm.GLM, QWEN):
                return FeatherPace(0.0, 0.0)
            raise ValueError("未登记的模型")

    with patch.object(transport, "Pace", Dispatch):
        yield
