"""A failed invitation page can authorize nothing, even if one response was truncated."""

import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from unittest.mock import patch

from .. import decision31, launch28, launch40, replay35, reply39, routes16, server
from ..v48c.recovery import read_only

INCOMPLETE = "邀约回应重答未取得完整文本回执"


def verify_page(folder, spec, key, model, phase, prompts, answers):
    """Independently verify all physical receipts, including any network retries."""
    seed, day, actor, slot = key.split("/")
    attempts = list(range(1, launch28.MAX_ANSWERS + 1))
    if (
        slot != "social"
        or spec["assignments"][seed][int(actor)] != model
        or list(prompts) != attempts
        or len(answers) != len(attempts)
        or not any(isinstance(raw, str) for raw in answers)
        or None not in answers
    ):
        raise ValueError("未取得完整的邀约截断及文本重答记录")

    prefix = f"{key}/{phase}/"
    with read_only(folder) as db:
        rows = db.execute(
            "SELECT k,model,digest,fee,reply FROM calls WHERE k GLOB ?", (prefix + "*",)
        ).fetchall()
    for _, _, _, _, blob in rows:
        if not blob:
            raise ValueError("邀约回执缺失")
        call = server.unpack(blob)
        if call.get("error"):
            continue  # Receipts checks that each transport error really was retried.
        if (
            call.get("refusal") is not False
            or call.get("redacted") is not False
            or call.get("finish") not in ("stop", "length")
            or not isinstance(call.get("raw"), str)
        ):
            raise ValueError("邀约回执含拒答、脱敏或不明结束状态")

    plan = {
        "models": [dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in spec["models"]],
        "exchange_assumption": spec["exchange"],
    }
    bounds = {"cap": launch40.budget(spec), "seed": int(seed), "end": int(day)}
    with closing(sqlite3.connect(":memory:")) as scratch:
        scratch.execute("CREATE TABLE calls(k PRIMARY KEY,model,digest,fee,reply)")
        scratch.executemany("INSERT INTO calls VALUES(?,?,?,?,?)", rows)
        receipts = replay35.Receipts(scratch, plan, bounds, int(day))
        for number, raw in zip(attempts, answers, strict=True):
            if receipts(prefix + str(number), model, prompts[number]) != raw:
                raise ValueError("邀约回执与实际解析输入不一致")
        if receipts.calls.keys() != receipts.used:
            raise ValueError("存在额外的邀约回执")


@contextmanager
def protocol(folder, spec):
    # Bind the exact same ledger key in concurrent live decisions and in log-only replay.
    window = ContextVar("invitation_window")
    request = decision31.Session.request
    replay = decision31.replay
    collect = reply39.collect

    def request_bound(session, route, messages, budget):
        token = window.set((session.context.key, route))
        try:
            return request(session, route, messages, budget)
        finally:
            window.reset(token)

    def replay_bound(row):
        token = window.set((row["key"], row["route"]))
        try:
            return replay(row)
        finally:
            window.reset(token)

    def collect_checked(obs, ask):
        def ask_page(phase, render, decode):
            prompts, answers = {}, []

            def remember(number):
                # The original retry loop appends the previous validation error in place.
                prompts[number] = render(number)
                return prompts[number]

            def parse(raw):
                answers.append(raw)
                return decode(raw)

            try:
                return ask(phase, remember, parse)
            except ValueError as exc:
                if str(exc) != INCOMPLETE or window.get(None) is None:
                    raise
                key, model = window.get()
                verify_page(folder, spec, key, model, phase, prompts, answers)
                # reply39.collect records 技术未执行. Keep every failed step, including
                # the original None, and let the resident make their own active choice.
                return None

        return collect(obs, ask_page)

    with (
        patch.object(decision31.Session, "request", request_bound),
        patch.object(decision31, "replay", replay_bound),
        patch.object(reply39, "collect", collect_checked),
    ):
        yield
