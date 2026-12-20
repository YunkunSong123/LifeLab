"""Read-only verification of probe35 calls, decisions and supplied day boundaries."""

import json
import math
import zlib
from collections import Counter
from copy import deepcopy
from types import SimpleNamespace

from . import (
    admit21,
    audit30,
    cognition17,
    confirm33,
    decision31,
    engine,
    launch28,
    meter21,
    policy,
    routes16,
    screen16,
    server,
    session33,
    watch27,
)

INVALID = (ValueError, TypeError, KeyError, IndexError, AttributeError, zlib.error)


class Receipts:
    """Rebuild payloads with the runtime router. Never invoke its network dispatcher."""

    def __init__(self, db, plan, spec, completed):
        self.router = launch28.ReliableMeter(
            SimpleNamespace(db=db), plan, spec["cap"], submit=None, offline=True
        )
        self.calls = {}
        self.pending = 0
        self.used = set()
        self.verified = {}
        self.models = Counter()
        self.phases = Counter()
        self.retries = 0
        self.fee = 0.0
        for key, model, digest, fee, reply in db.execute(
            "SELECT k,model,digest,fee,reply FROM calls"
        ):
            parts = key.split("/")
            if (
                len(parts) >= 5
                and parts[0] == str(spec["seed"])
                and parts[1].isdigit()
                and completed < int(parts[1]) <= spec["end"]
            ):
                self.pending += 1
                continue
            self.calls[key] = model, digest, fee, reply
            if isinstance(fee, (float, int)) and math.isfinite(fee):
                self.fee += fee

    def __call__(self, key, model, messages):
        route = self.router.route_for(key, model, messages)
        digest = policy.fingerprint(routes16.payload(route, messages))
        retry = 0
        while True:
            attempt = f"{key}/net/{retry}" if retry else key
            if attempt in self.used:
                raise ValueError(f"重复使用同一请求 {attempt}")
            if attempt not in self.calls:
                raise ValueError(f"缺少请求 {attempt}")
            self.used.add(attempt)
            if retry:
                self.retries += 1
            bound, sent, fee, blob = self.calls[attempt]
            if bound != model or sent != digest:
                raise ValueError(f"请求模型或载荷指纹不符 {attempt}")
            if blob is None or fee is None:
                raise ValueError(f"已结算日缺少回执或费用 {attempt}")
            call = server.unpack(blob)
            screen16.audit_call(route, call, input_limit=route["input_reserve"])
            charge = screen16.charge(route, call, self.router.exchange, meter21.reserve)
            if not math.isclose(charge, fee, rel_tol=0, abs_tol=1e-12):
                raise ValueError(f"回执与计费金额不符 {attempt}")
            if call.get("error") and call["error"] not in watch27.TRANSIENT:
                raise ValueError(f"不可重试的传输错误 {attempt}")
            self.models[model] += 1
            self.phases["/".join(key.split("/")[3:-1])] += 1
            if call.get("error"):
                retry += 1
                continue
            raw = (
                None
                if call.get("finish") == "length" or call.get("refusal")
                else call.get("raw")
            )
            self.verified[key] = model, digest, raw
            return raw

    def cached(self, key, model, messages):
        """Require the independently simulated day to reproduce the payload fingerprint."""
        route = self.router.route_for(key, model, messages)
        expected, digest, raw = self.verified[key]
        if expected != model or digest != policy.fingerprint(
            routes16.payload(route, messages)
        ):
            raise ValueError(f"从前一日重建的请求不符 {key}")
        return raw


def replay_window(session, key, row, event):
    seed, day, actor, slot = key.split("/")
    if int(actor) not in range(len(session.routes)) or slot not in (
        "work",
        "market",
        "social",
    ):
        raise ValueError("决策居民或窗口类型超出登记范围")
    route = session.routes[int(actor)]
    if row["key"] != key or row["status"] != "valid" or row["route"] != route:
        raise ValueError("决策窗口、模型分配或有效状态不符")
    obs = json.loads(row["messages"][1]["content"])
    if obs["日"] != int(day) or obs["分钟"] != event["time"]:
        raise ValueError("决策时点不符")
    aliases = cognition17.aliases(
        f"view17/{seed}/{day}/{actor}/{event['time']}/{slot}", ["pass", *event["menu"]]
    )
    budget = None if slot == "social" else 256
    view = cognition17.Presentation(
        row["messages"], aliases, budget, policy.UNLIMITED if slot == "social" else None
    )
    if (
        row["mapping"] != aliases
        or row["budget"] != budget
        or row["hash"] != policy.fingerprint([route, view.messages, aliases, budget])
    ):
        raise ValueError("菜单映射、输出上限或决策指纹不符")
    allowed = obs["可选顶层字段及合法值"]
    session.context.key = key
    session.context.validation = view, aliases.values(), allowed
    final = session.request(route, deepcopy(view.messages), budget)
    validation = session.context.validation_result
    for field in (
        "answerNumber",
        "emptyFieldsOmitted",
        "phases31",
        "socialMiss36",
        "draftHash33",
        "confirmation33",
        "menu41",
        "leisureMiss41",
    ):
        if (field in validation) != (field in row) or validation.get(field) != row.get(
            field
        ):
            raise ValueError(f"原始回执与决策记录不符 {field}")
    if row["attempts"] != [{"raw": final}]:
        raise ValueError("原始回执与结算输入不符")
    result = policy.validate(
        view.decode(final), aliases.values(), allowed, message_words=view.message_words
    )
    if list(result) != row["result"] or result[0] != event["pick"]:
        raise ValueError("决策结果与实际执行不符")


def session_for(log):
    for row in log.values():
        scope = row.get("confirmation33", {}).get("scope34", {})
        if scope.get("earlyReselect36") or confirm33.missed_fields(row):
            return session33.ContinuingSession
    return session33.Session


def replay_world(previous, world, log, plan, receipts):
    state = deepcopy(previous)
    # Every request reads an already verified reply. No worker thread needs the database.
    session = session_for(log)(state, plan, SimpleNamespace(map=map), receipts.cached)
    engine.advance(state, decisions=session)
    if session.log != log:
        differences = [
            k
            for k in session.log.keys() | log.keys()
            if session.log.get(k) != log.get(k)
        ]
        raise ValueError(f"整日决策日志不符 {sorted(differences)[:5]}")
    counts, findings = audit30.check_day(state, session.log)
    if findings:
        raise ValueError(f"整日重放未通过日检 {dict(findings)}")
    if "decisionAudit" in world:
        state["decisionAudit"] = dict(counts)
    if not world["history"]:
        state["history"].clear()
    # SQLite checkpoints pass through JSON (tuples and integer dictionary keys).
    restored = server.unpack(server.pack(state))
    if restored != world:
        changed = sorted(
            k for k in restored.keys() | world.keys() if restored.get(k) != world.get(k)
        )
        raise ValueError(f"整日世界状态不符 {changed}")


def check(db, days, *, initial=None):
    """Check a prefix of closed days. Supply its starting state to regenerate day one too.

    Calls, fees and phase counts cover physical attempts for this prefix, including
    network retries. Later calls are counted only, and survey responses are not used.
    """
    days = list(days)
    spec = json.loads(db.execute("SELECT spec FROM meta WHERE id=1").fetchone()[0])
    plan = admit21.plan21()
    plan["models"] = [
        dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]
    ]
    completed = max((w["day"] for w, _ in days), default=spec["start"])
    receipts = Receipts(db, plan, spec, completed)
    errors = []
    if initial is not None and (
        initial["day"] != spec["start"] or initial["seed"] != spec["seed"]
    ):
        errors.append({"key": "initial", "reason": "起始世界的日期或种子不符"})
    replayed = []
    menus_only = []
    verified = 0
    previous = initial
    for index, (world, log) in enumerate(days, spec["start"] + 1):
        day = world["day"]
        seed = world["seed"]
        if day != index or day > spec["end"] or seed != spec["seed"]:
            errors.append({"key": str(day), "reason": "诊断日序或世界种子不符"})
        events = {
            f"{seed}/{day}/{e['actor']}/{e['slot']}": e
            for e in world["evidence"]
            if e["kind"] == "choice"
        }
        session = session_for(log)(world, plan, None, receipts)
        for key, row in log.items():
            try:
                replay_window(session, key, row, events[key])
                verified += 1
            except INVALID as exc:
                errors.append({"key": key, "reason": str(exc)})
        try:
            session33.verify_day(world, log)
            decision31.verify_day(world, log)
            _, findings = audit30.check_day(world, log)
            if findings:
                raise ValueError(f"日检异常 {dict(findings)}")
            if previous is None:
                menus_only.append(day)
            else:
                replay_world(previous, world, log, plan, receipts)
                replayed.append(day)
        except INVALID as exc:
            errors.append({"key": str(day), "reason": str(exc)})
        previous = world
    for key in sorted(receipts.calls.keys() - receipts.used):
        errors.append({"key": key, "reason": "已结算范围内存在未使用的请求"})
    return {
        "ok": not errors,
        "errors": errors,
        "days": len(days),
        "windows": sum(len(log) for _, log in days),
        "verifiedWindows": verified,
        "calls": len(receipts.calls),
        "verifiedCalls": sum(receipts.models.values()),
        "networkRetries": receipts.retries,
        "pendingCalls": receipts.pending,
        "fee": round(receipts.fee, 10),
        "byModel": dict(receipts.models),
        "byPhase": dict(receipts.phases),
        "worldReplays": replayed,
        "menusOnly": menus_only,
    }
