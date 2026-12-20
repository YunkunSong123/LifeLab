"""Formal 0.28: network delivery and actionable decisions are separate concerns."""

import argparse
import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from . import (
    admit21,
    engine,
    format22,
    launch21,
    launch27,
    meter21,
    policy,
    probes21,
    routes16,
    server,
    survival26,
    watch27,
)

ROOT = launch21.ROOT
FOLDER = ROOT / "runs/formal28"
REGISTRATION = ROOT / "plan/formal28.json"
MAX_ANSWERS = 8
NETWORK_STOP = watch27.NETWORK_STOP.removeprefix("ValueError: ")


def normalize(view, raw, choices, allowed, *, typed_codes=False):
    if typed_codes and policy.valid_size(raw, view.message_words):
        from . import choice31

        response = choice31.parse(raw)
        code = response.get("pick")
        if type(code) is int and str(code) in view.mapping:
            response["pick"] = str(code)
            raw = policy.encode(response)
    # Decode first, so duplicate keys, invented aliases and malformed JSON stay invalid.
    decoded = json.loads(view.decode(raw))
    if decoded.get("extra") == "外卖" and decoded.get("pick") == "0":
        if json.loads(view.messages[1]["content"]).get("外卖须补食材"):
            raise ValueError("外卖须同时选择补充食材")
    empty = [
        name
        for name in (
            "extra",
            "aid",
            "pool",
            "outing",
            *(("leisure",) if allowed and "leisure" in allowed else ()),
            *(("hours",) if allowed and "hours" in allowed else ()),
            "shift",
            "care",
            "budget",
            "housing",
            *(("asset",) if typed_codes else ()),
            "goal",
            "reflection",
            "message",
            *(("to",) if view.message_words == policy.UNLIMITED else ()),
        )
        if name in decoded and decoded[name] in ("", None)
    ]
    if empty:
        original = json.loads(raw)
        for name in empty:
            del original[name]
        raw = policy.encode(original)
    policy.validate(
        view.decode(raw), choices, allowed, message_words=view.message_words
    )
    return raw


class StrictSession(survival26.SurvivalSession):
    typed_codes = False

    def present(self, w, p, t, slot, choices, facts):
        view = super().present(w, p, t, slot, choices, facts)
        self.context.validation = (view, choices, facts.get("附加选项"))
        return view

    def request(self, route, messages, budget):
        from .letters29 import SOCIAL_TOKENS

        view, choices, allowed = self.context.validation
        budgets = (
            (None,) if view.message_words == policy.UNLIMITED else (256, SOCIAL_TOKENS)
        )
        if self.settling or budget != view.budget or budget not in budgets:
            raise ValueError("未登记的请求")
        raw = None
        for number in range(1, MAX_ANSWERS + 1):
            if view.message_words == policy.UNLIMITED and number > 1:
                from . import forms30

                messages[0]["content"] = view.messages[0][
                    "content"
                ] + forms30.correction(view, raw)
            elif number == 2:
                messages[0]["content"] += format22.RETRY
            elif number == 3:
                messages[0]["content"] += (
                    '仅返回 {"pick":"当前菜单中的三位编号"}，不附加其他字段。'
                )
            elif number == 4 and self.typed_codes:
                options = json.loads(view.messages[1]["content"])["选项"]
                examples = [policy.encode({"pick": row["编号"]}) for row in options]
                messages[1]["content"] += (
                    "\n请自主选择一个有效JSON，依次对应以上选项。\n"
                    + "\n".join(examples)
                )
            key = f"{self.context.key}/{number}"
            raw = self.send(key, route, messages)
            try:
                answer = normalize(
                    view, raw, choices, allowed, typed_codes=self.typed_codes
                )
                self.context.validation_result = {
                    "answerNumber": number,
                    "emptyFieldsOmitted": answer != raw
                    and set(json.loads(answer)) != set(json.loads(raw)),
                }
                if self.typed_codes and type(json.loads(raw).get("pick")) is int:
                    self.context.validation_result["integerCode"] = True
                return answer
            except ValueError:
                continue
        raise ValueError(f"{self.context.key} 连续无效回答，保留日初存档，不替居民选择")

    def ask(self, w, p, minute, slot, menu, **facts):
        result = super().ask(w, p, minute, slot, menu, **facts)
        if self.log[self.context.key]["status"] != "valid":
            raise ValueError("无有效决策，禁止回退结算")
        if not self.settling and not self.replaying:
            self.log[self.context.key].update(self.context.validation_result)
        return result


class ReliableMeter(launch27.FormalMeter):
    def __init__(self, journal, plan, limit, submit, offline=False):
        super().__init__(journal, plan, limit, submit, offline)
        self.folder = Path(self.db.execute("PRAGMA database_list").fetchone()[2]).parent

    def route_for(self, key, model, messages):
        from . import social30
        from .letters29 import INSTRUCTION, SOCIAL_TOKENS

        route = super().route_for(key, model, messages)

        if "/social/" in key and social30.INSTRUCTION in messages[0]["content"]:
            return dict(route, max_tokens=None, input_reserve=routes16.SOCIAL_INPUT)
        if "/social/" in key and INSTRUCTION in messages[0]["content"]:
            return dict(route, max_tokens=SOCIAL_TOKENS)
        return route

    def __call__(self, key, model, messages):
        number = 0
        while True:
            attempt = key if not number else f"{key}/net/{number}"
            with self.lock:
                cached = self.db.execute(
                    "SELECT 1 FROM calls WHERE k=?", (attempt,)
                ).fetchone()
            if not cached and number:
                if (self.folder / "PAUSE").exists():
                    self.fail("已暂停网络重试")
                delay = min(60, 2 ** min(number, 6))
                if not self.offline and self.stop.wait(delay):
                    raise ValueError(self.error)
            try:
                return super().__call__(attempt, model, messages)
            except ConnectionError as exc:
                if str(exc) not in watch27.TRANSIENT:
                    raise ValueError("无法确认的传输异常，停止结算") from exc
                number += 1


def specification(plan):
    spec = launch27.specification(plan)
    spec.update(
        stage="formal28",
        maxAnswers=MAX_ANSWERS,
        networkRetries="same payload, separate receipts",
    )
    for name in ("launch28", "watch27"):
        spec["source"][name] = policy.fingerprint(
            (ROOT / "town" / (name + ".py")).read_text("utf8")
        )
    return spec


def check(plan):
    spec = specification(plan)
    if spec != json.loads(REGISTRATION.read_text("utf8")):
        raise ValueError("正式配置与登记不符")
    previous, limit = launch27.check(plan)
    prior = launch27.FOLDER
    if not (prior / "PAUSE").exists():
        raise ValueError("0.27 尚未暂停")
    with closing(
        sqlite3.connect((prior / "study.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        if json.loads(db.execute("SELECT spec FROM meta").fetchone()[0]) != previous:
            raise ValueError("旧账本登记不符")
        spent, pending = db.execute(
            "SELECT sum(fee),count(*)-count(reply) FROM calls"
        ).fetchone()
        if pending or spent is None or spent >= limit:
            raise ValueError("旧账本未结清或已超预算")
    return spec, limit - spent


def simulate(
    journal,
    plan,
    meter,
    *,
    session_type=StrictSession,
    settings=launch27.SETTINGS,
    stage="formal28",
):
    launch27.initialize(journal, plan, meter, settings)
    seeds, days = launch21.STAGES["formal"]
    with ThreadPoolExecutor(16) as pool:
        for arm in range(1, len(seeds) + 1):
            w = journal.latest(arm)
            while w["day"] < days and any(p["alive"] for p in w["people"]):
                if (meter.folder / "PAUSE").exists():
                    raise ValueError("已在日界暂停")
                start = time.monotonic()
                session = session_type(w, plan, pool, meter)
                prior = [item.copy() for item in w.get("invites39", [])]
                engine.advance(w, decisions=session)
                if w["cfg"].get("invite39"):
                    from . import proof39

                    proof39.verify_day(w, session.log, prior)
                if len(session.log) > 300 or any(
                    row["status"] != "valid" for row in session.log.values()
                ):
                    raise ValueError("决策异常，禁止结算")
                if any(
                    sum(p["minutes"].values()) != 1440
                    for p in w["people"]
                    if p["alive"] and p["born"] != w["day"]
                ):
                    raise ValueError("日程异常")
                alerts = []
                if w["cfg"].get("social30"):
                    from . import audit30

                    counts, errors = audit30.check_day(w, session.log)
                    if errors:
                        raise ValueError(f"第{w['day']}日决策与结算不符 {dict(errors)}")
                    if w["cfg"].get("simple38"):
                        from . import guard38

                        alerts = guard38.check_frequency(
                            journal.db, arm, w["day"], counts, session.log
                        )
                    elif getattr(session, "allow_format_miss", False):
                        audit30.check_frequency(journal.db, arm, w["day"], counts)
                    w["decisionAudit"] = dict(counts)
                surveys = probes21.collect(w, session.routes, pool, meter)
                journal.checkpoint(arm, w, session.log, surveys)
                if alerts:
                    with (meter.folder / "guard38.jsonl").open(
                        "a", encoding="utf8"
                    ) as stream:
                        for alert in alerts:
                            print(json.dumps(alert, ensure_ascii=False), file=stream)
                print(
                    stage,
                    arm,
                    w["day"],
                    len(session.log),
                    round(meter.spent, 5),
                    round(time.monotonic() - start, 1),
                    flush=True,
                )


def run(
    plan,
    spec,
    limit,
    submit,
    *,
    folder=None,
    session_type=StrictSession,
    settings=launch27.SETTINGS,
    offline=False,
):
    folder = folder or FOLDER
    stage = spec["stage"]
    delay = 30
    while True:
        if (folder / "PAUSE").exists():
            raise ValueError("手动暂停")
        journal = meter21.Journal(folder / "study.sqlite", spec)
        with closing(journal.db):
            meter = (
                ReliableMeter(journal, plan, limit, submit, offline=True)
                if offline else ReliableMeter(journal, plan, limit, submit)
            )
            started = time.monotonic()
            try:
                simulate(
                    journal,
                    plan,
                    meter,
                    session_type=session_type,
                    settings=settings,
                    stage=stage,
                )
            except ValueError as exc:
                if offline or str(exc) != NETWORK_STOP:
                    raise
                with journal.db:
                    rows = journal.db.execute(
                        "SELECT reply FROM calls ORDER BY rowid DESC LIMIT 64"
                    )
                    calls = [
                        server.unpack(blob) if blob else {"halt": True}
                        for (blob,) in rows
                    ]
                if any(
                    c.get("halt")
                    or (c.get("error") and c["error"] not in watch27.TRANSIENT)
                    for c in calls
                ):
                    raise
            else:
                summary = launch21.summarize(journal, "formal", plan)
                summary.update(阶段=stage, 协议摘要=policy.fingerprint(spec))
                (folder / "summary.json").write_text(
                    json.dumps(summary, ensure_ascii=False, indent=2), "utf8"
                )
                return
        if time.monotonic() - started > 600:
            delay = 30
        while not (folder / "PAUSE").exists():
            watch27.log(f"传输中断，{delay}秒后检测连接，保留全部回执")
            time.sleep(delay)
            delay = min(delay * 2, 300)
            if watch27.online():
                break


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-formal", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec, limit = check(plan)
    print("0.28 累计估算上限", limit, flush=True)
    if args.start_formal:
        with launch21.exclusive(FOLDER):
            keys = routes16.credentials({route["service"] for route in plan["models"]})

            def submit(route, body):
                return routes16.submit(route, body, keys[route["service"]])

            (FOLDER / "manifest.json").write_text(
                REGISTRATION.read_text("utf8"), "utf8"
            )
            run(plan, spec, limit, submit)


if __name__ == "__main__":
    main()
