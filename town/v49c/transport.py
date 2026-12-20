"""Model-local pacing at physical dispatch, with the original receipt and billing rules."""

import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from threading import Condition
from unittest.mock import patch

from .. import (
    launch28,
    menu41,
    meter21,
    policy,
    probes21,
    routes16,
    screen16,
    server,
    watch27,
)
from ..v48.session import BalancedSession
from .limits import DETAILS, QWEN, SCHEDULE, ObserveLimits, Pace


class PacedMeter(launch28.ReliableMeter):
    def __init__(self, journal, plan, limit, submit, offline=False):
        super().__init__(journal, plan, limit, submit, offline)
        self.changed = Condition(self.lock)
        self.paces = {model: Pace.for_model(model) for model in self.routes}
        if not offline:
            for model, pace in self.paces.items():
                row = self.db.execute(
                    "SELECT started,elapsed,reply FROM calls WHERE model=? "
                    "ORDER BY started+elapsed DESC, rowid DESC LIMIT 1",
                    (model,),
                ).fetchone()
                pace.restore(row, time.time(), time.monotonic())

    def __call__(self, key, model, messages):
        route = self.route_for(key, model, messages)
        body = routes16.payload(route, messages)
        digest = policy.fingerprint(body)
        hold = meter21.reserve(route, self.exchange)
        retry = 0
        while True:
            attempt = key if retry == 0 else f"{key}/net/{retry}"
            with self.lock:
                hit = self.db.execute(
                    "SELECT model,digest,reply FROM calls WHERE k=?", (attempt,)
                ).fetchone()
                if hit:
                    if hit[:2] != (model, digest) or hit[2] is None:
                        self.fail("请求变更或回执缺失 " + attempt)
                    call = server.unpack(hit[2])
                else:
                    self.reserve_attempt(attempt, model, digest, hold)
            if not hit:
                call = self.transmit(attempt, model, route, body, hold)
            try:
                with self.lock:
                    return self.result(route, call)
            except ConnectionError as exc:
                if str(exc) not in watch27.TRANSIENT:
                    self.fail("无法确认的传输异常，停止结算")
                retry += 1

    def reserve_attempt(self, key, model, digest, hold):
        # Called with the journal lock. Condition.wait releases it. Never pre-book
        # a send time or hold money for a blocked or queued request.
        pace = self.paces[model]
        while True:
            if self.stop.is_set():
                raise ValueError(self.error)
            if (self.folder / "PAUSE").exists():
                self.fail("已暂停派发，保留全部回执")
            now = time.monotonic()
            busy = pace.outstanding and (model == QWEN or pace.recovering)
            delay = 0 if self.offline else pace.ready - now
            if not busy and delay <= 0:
                break
            self.changed.wait(timeout=1 if busy else min(1, delay))

        if self.spent + hold > self.limit:
            self.fail("累计费用与在途预留已到预算保护线")
        with self.db:
            if self.db.execute("SELECT 1 FROM calls WHERE k=?", (key,)).fetchone():
                self.fail("同一窗口重复派发")
            self.db.execute(
                "INSERT INTO calls VALUES(?,?,?,?,NULL,?,NULL)",
                (key, model, digest, hold, time.time()),
            )
        pace.dispatched(time.monotonic())
        self.spent += hold

    def transmit(self, key, model, route, body, hold):
        details = {"dimension": "unknown", "retryAfter": 0}
        token = DETAILS.set(details)
        start = time.monotonic()
        try:
            call = self.submit(route, body)
        except Exception:  # noqa: BLE001 - stop on any unconfirmed send and suppress raw details
            # The row stays unresolved, so no restart can resend an uncertain call.
            self.error = "请求意外中断，核对在途记录"
            self.stop.set()
            raise ValueError(self.error) from None
        finally:
            DETAILS.reset(token)
        elapsed = time.monotonic() - start
        if call.get("error") == "HTTP 429":
            call["limit49c"] = details
        fee = screen16.charge(route, call, self.exchange, meter21.reserve)
        with self.changed:
            pace = self.paces[model]
            was_recovering = pace.recovering
            now = time.monotonic()
            pace.received(model, call, now, elapsed)
            with self.db:
                self.db.execute(
                    "UPDATE calls SET fee=?,reply=?,elapsed=? WHERE k=?",
                    (fee, server.pack(call), elapsed, key),
                )
            self.spent += fee - hold
            self.changed.notify_all()
            if self.spent > self.limit:
                self.fail("实际费用超出保护线")
            if (
                not self.offline
                and call.get("error") in watch27.TRANSIENT
                and not call.get("halt")
            ):
                watch27.log(
                    f"{model} {call['error']} {details['dimension']} "
                    f"等待 {pace.ready - now:.1f} 秒，仅暂停该模型"
                )
            elif not self.offline and was_recovering and not pace.recovering:
                watch27.log(f"{model} 恢复，当前最小间隔 {pace.interval:.2f} 秒")
        return call


class ModelQueues:
    """Dedicate lanes within the existing 16 workers so a slow model cannot occupy all."""

    def __init__(self, pool, routes, meter):
        self.pool = pool
        self.routes = routes
        self.meter = meter

    def map(self, resolve, tasks):
        tasks = list(tasks)
        groups = defaultdict(list)
        for index, task in enumerate(tasks):
            actor = task["id"] if isinstance(task, dict) else task[0]
            groups[self.routes[actor]].append((index, task))
        results = [None] * len(tasks)

        def process(lane):
            for index, task in lane:
                if self.meter.stop.is_set():
                    raise ValueError(self.meter.error)
                results[index] = resolve(task)

        futures = []
        workers = SCHEDULE["workers"]
        for model, group in groups.items():
            count = min(len(group), workers.get(model, workers["other"]))
            for index in range(count):
                futures.append(self.pool.submit(process, group[index::count]))
        try:
            for future in as_completed(futures):
                future.result()
        except BaseException:
            self.meter.stop.set()
            for future in futures:
                future.cancel()
            raise
        return results


class ScheduledSession(BalancedSession):
    def __init__(self, world, plan, pool, send):
        if isinstance(send, PacedMeter) and isinstance(pool, ThreadPoolExecutor):
            pool = ModelQueues(pool, None, send)
        super().__init__(world, plan, pool, send)
        if isinstance(pool, ModelQueues):
            pool.routes = self.routes


@contextmanager
def protocol():
    collect = probes21.collect

    def scheduled_surveys(world, routes, pool, meter):
        if isinstance(meter, PacedMeter) and isinstance(pool, ThreadPoolExecutor):
            pool = ModelQueues(pool, routes, meter)
        return collect(world, routes, pool, meter)

    with (
        patch.object(launch28, "ReliableMeter", PacedMeter),
        patch.object(routes16, "NoRedirect", ObserveLimits),
        patch.object(menu41, "MenuSession", ScheduledSession),
        patch.object(probes21, "collect", scheduled_surveys),
    ):
        yield
