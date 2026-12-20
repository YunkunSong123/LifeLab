"""Remove legacy serial dispatch for Qwen without changing prompts or settlement order."""

import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from unittest.mock import patch

from .. import launch28
from ..v49c import transport
from ..v49c.limits import QWEN, Pace
from ..v49e import feather


def schedule(spec):
    # Each resident has at most one independent task in a batch. Dependent
    # requests (an action, its target and confirmation) stay on the same lane.
    workers = dict(spec["transport49c"]["workers"])
    assignments = [Counter(routes) for routes in spec["assignments"].values()]
    workers[QWEN] = max(counts[QWEN] for counts in assignments)
    size = max(
        sum(min(n, workers.get(model, workers["other"])) for model, n in counts.items())
        for counts in assignments
    )
    return {"workers": workers, "pool": size}


def check_capacity(spec):
    account = feather.metadata(feather.PLAN_PATH, feather.key())
    model = feather.metadata(feather.MODEL_PATH)
    units = account.get("concurrency")
    cost = model.get("concurrency_cost")
    if type(units) is not int or type(cost) is not int or cost <= 0:
        raise ValueError("无法核对账户和模型并发单位")
    required = spec["parallel49h"]["workers"][QWEN]
    if units < required * cost:
        raise ValueError("账户并发额度低于登记的居民并发数")
    return {"accountUnits": units, "unitsPerRequest": cost, "residents": required}


class ParallelPace(Pace):
    @classmethod
    def for_model(cls, model):
        if model == QWEN:
            return cls(0.0, 0.0)
        return Pace.for_model(model)

    def restore(self, recent, wall, now):
        super().restore(recent, wall, now)
        if self.recovering:
            self.blocked_until = self.ready
        else:
            self.ready = 0.0
        self.interval = 0.0

    def received(self, model, call, now, elapsed):
        # Keep Retry-After, backoff and the serial recovery probe. Responses
        # started before the cooldown cannot reopen the gate early.
        super().received(model, call, now, elapsed)
        if not self.recovering:
            self.interval = 0.0
            self.ready = self.blocked_until
        call["pace49c"].update(
            interval=self.interval, nextAt=time.time() + max(0, self.ready - now)
        )
        call["parallel49h"] = {"outstandingAfter": self.outstanding}


@contextmanager
def protocol(config):
    original = transport.PacedMeter.reserve_attempt
    capacity = config["workers"][QWEN]

    def reserve(meter, key, model, digest, hold):
        if model != QWEN:
            return original(meter, key, model, digest, hold)
        pace = meter.paces[model]
        while True:
            if meter.stop.is_set():
                raise ValueError(meter.error)
            if (meter.folder / "PAUSE").exists():
                meter.fail("已暂停派发，保留全部回执")
            limit = 1 if pace.recovering else capacity
            delay = 0 if meter.offline else pace.ready - time.monotonic()
            if pace.outstanding < limit and delay <= 0:
                break
            meter.changed.wait(timeout=min(1, delay) if delay > 0 else 1)

        # Same transaction and budget guard as the archived serial meter.
        if meter.spent + hold > meter.limit:
            meter.fail("累计费用与在途预留已到预算保护线")
        with meter.db:
            if meter.db.execute("SELECT 1 FROM calls WHERE k=?", (key,)).fetchone():
                meter.fail("同一窗口重复派发")
            meter.db.execute(
                "INSERT INTO calls VALUES(?,?,?,?,NULL,?,NULL)",
                (key, model, digest, hold, time.time()),
            )
        pace.dispatched(time.monotonic())
        meter.spent += hold

    def pool(max_workers):
        return ThreadPoolExecutor(max_workers=max(max_workers, config["pool"]))

    with (
        patch.object(
            transport, "SCHEDULE", dict(transport.SCHEDULE, workers=config["workers"])
        ),
        patch.object(transport, "Pace", ParallelPace),
        patch.object(transport.PacedMeter, "reserve_attempt", reserve),
        patch.object(launch28, "ThreadPoolExecutor", pool),
    ):
        yield
