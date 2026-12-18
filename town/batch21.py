"""Collect one simultaneous window, then settle in original engine order."""

from copy import deepcopy
from threading import local

from . import format22, society
from .cognition17 import AgentSession


class Preview:
    assisted = True
    feedback = True

    def __init__(self, session):
        self.routes = session.routes
        self.locks = session.locks
        self.log = {}
        self.pending = []

    def ask(self, w, p, t, slot, menu, **facts):
        self.pending.append((p["id"], t, slot, menu, facts))
        self.log[f"{w['seed']}/{w['day']}/{p['id']}/{slot}"] = {"status": "fallback"}
        return "pass", ""


class BatchController(society.Controller):
    def phase(self, method, w, people, arg):
        proxy = Preview(self.session)
        shadow = deepcopy(w)
        planner = society.Controller(proxy)
        planner.used = self.used.copy()
        group = [shadow["people"][p["id"]] for p in people]
        getattr(planner, method)(shadow, group, arg)
        session = self.session

        def resolve(task):
            person, t, slot, menu, facts = task
            session.ask(w, w["people"][person], t, slot, menu, **facts)

        list(session.pool.map(resolve, proxy.pending))
        # The real pass checks the request fingerprint before reading each cached decision.
        session.settling = True
        try:
            return getattr(super(), method)(w, people, arg)
        finally:
            session.settling = False

    def work(self, w, ready, reserved):
        return self.phase("work", w, ready, reserved)

    def orders(self, w, people, price):
        return self.phase("orders", w, people, price)

    def social(self, w, available, t):
        return self.phase("social", w, available, t)


class Session(AgentSession):
    controller = BatchController
    settling = False

    def present(self, w, p, t, slot, choices, facts):
        view = super().present(w, p, t, slot, choices, facts)
        return format22.clarify(view, slot)

    def __init__(self, n, seed, plan, pool, send):
        self.context = local()
        self.pool = pool
        self.send = send
        super().__init__(n, seed, self.request, plan=plan)

    def ask(self, w, p, minute, slot, menu, **facts):
        self.context.key = f"{w['seed']}/{w['day']}/{p['id']}/{slot}"
        self.context.attempt = 0
        return super().ask(w, p, minute, slot, menu, **facts)

    def request(self, route, messages, budget):
        if self.settling or budget != 256:
            raise ValueError("未预先登记的决策请求")
        self.context.attempt += 1
        if self.context.attempt == 2:
            messages[0]["content"] += format22.RETRY
        return self.send(f"{self.context.key}/{self.context.attempt}", route, messages)
