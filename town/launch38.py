"""A separate short validation and two fresh formal towns with roster-based interactions."""

import argparse
import hashlib
import json
import sqlite3
from contextlib import closing

from . import (
    admit21,
    guard38,
    launch21,
    launch28,
    launch29,
    launch30,
    policy,
    routes16,
    session33,
    simple38,
)

ROOT = launch21.ROOT
FOLDER = ROOT / "runs/formal32"
TRIAL = ROOT / "runs/probe38b"
REGISTRATION = ROOT / "plan/formal32.json"
SETTINGS = {**launch30.SETTINGS, "simple38": True}
TRIAL_DAYS = 2
TRIAL_CAP = 2


def ledger(folder, spec, expected):
    path = folder / "study.sqlite"
    if launch29.read(folder / "manifest.json") != spec:
        raise ValueError("账本与登记文件不符")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        if json.loads(db.execute("SELECT spec FROM meta").fetchone()[0]) != spec:
            raise ValueError("数据库中的登记不符")
        if dict(db.execute("SELECT id,max(day) FROM frames GROUP BY id")) != expected:
            raise ValueError("账本天数不符")
        n, done, billed, cost = db.execute(
            "SELECT count(*),count(reply),count(fee),sum(fee) FROM calls"
        ).fetchone()
        if not n or done != n or billed != n or not cost:
            raise ValueError("回执或费用不完整")
        return n, round(cost, 10)


def candidate(plan):
    original, _ = launch30.check(plan, archived=True)
    old = launch30.FOLDER
    if hashlib.sha256((old / "study.sqlite").read_bytes()).hexdigest() != (
        "9028ee53f2c45ff04d1b6df50cebd8da20702cf6f114fef0c2a69d89be7d9448"
    ):
        raise ValueError("暂停的 0.31 账本已变更")
    n, cost = ledger(old, original, {1: 14, 2: 0})
    if (n, cost) != (5979, 4.11347988):
        raise ValueError("原轮次费用或调用数不符")
    pilot = ROOT / "runs/probe38"
    first = launch29.read(pilot / "manifest.json")
    if not (pilot / "PAUSE").is_file() or policy.fingerprint(first) != (
        "a7058ac82b532a35e3c6e7ddb9127435a1b103f20408e118324094c04d45195d"
    ):
        raise ValueError("初次短试未隔离")
    spec = launch30.specification(plan)
    for key in ("assignments", "models", "days", "settings", "exchange", "defaults"):
        if original[key] != spec[key]:
            raise ValueError("非社交实验条件变化 " + key)
    spec.update(
        stage="formal32",
        settings=SETTINGS,
        previousSpend={
            **original["previousSpend"],
            "formal31": cost,
            "probe38Reserved": first["cap"],
        },
        predecessor=policy.fingerprint(original),
        correspondence={
            "actions": list(simple38.SIGNALS),
            "optionalMoods": list(simple38.MOODS),
            "maxRecipients": simple38.MAX_PEOPLE,
            "freeText": False,
            "formMaxTokens": routes16.DIRECT_LIMIT,
            "shuffleLabels": True,
            "oneActiveProjectPerPairAndType": True,
            "atomicRoster": True,
            "transactionsSinglePeerOnly": True,
        },
    )
    for name in ("guard38", "simple38", "launch38", "proof38"):
        spec["source"][name] = policy.fingerprint(
            (ROOT / "town" / (name + ".py")).read_text("utf8")
        )
    protocol = spec["decisionProtocol"]
    protocol.update(
        social="simple38", targetRetryFromAttempt=2, actionRetryFromAttempt=2
    )
    protocol["formatIsolation"].update(
        socialTargetOnly="warn below the percentage unless actor limit is reached",
        stopAtTargetPercent=guard38.RATE_PERCENT,
        stopAtActorMisses=guard38.ACTOR_LIMIT,
    )
    return spec


def trial_spec(spec):
    return {
        **spec,
        "stage": "probe38b",
        "candidate": policy.fingerprint(spec),
        "cap": TRIAL_CAP,
        "days": TRIAL_DAYS,
        "seed": launch21.STAGES["formal"][0][1],
        "start": 0,
        "end": TRIAL_DAYS,
    }


def registration(plan):
    spec = candidate(plan)
    trial = trial_spec(spec)
    n, cost = ledger(TRIAL, trial, {1: TRIAL_DAYS})
    proof = launch29.read(TRIAL / "verified.json")
    if (
        not 0 < cost <= TRIAL_CAP
        or proof["manifest"] != policy.fingerprint(trial)
        or proof["calls"] != n
        or proof["cost"] != cost
        or not proof["ok"]
        or proof["database"]
        != hashlib.sha256((TRIAL / "study.sqlite").read_bytes()).hexdigest()
    ):
        raise ValueError("简化社交验证或费用未通过")
    spec["previousSpend"]["probe38b"] = cost
    pilot = ROOT / "runs/probe38"
    receipt = pilot / "final-cost.json"
    if receipt.exists():
        prior = launch29.read(receipt)
        if (
            ledger(pilot, launch29.read(pilot / "manifest.json"), {1: prior["day"]})
            != (prior["calls"], prior["cost"])
            or not 0 < prior["cost"] <= spec["previousSpend"]["probe38Reserved"]
        ):
            raise ValueError("初次短试费用核验不符")
        del spec["previousSpend"]["probe38Reserved"]
        spec["previousSpend"]["probe38"] = prior["cost"]
    spec["validation38"] = policy.fingerprint(proof)
    return spec


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--validate-live", action="store_true")
    mode.add_argument("--start-formal", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    if args.validate_live:
        if FOLDER.exists() or (TRIAL / "verified.json").exists():
            raise ValueError("验证已封存或已进入正式阶段")
        spec = trial_spec(candidate(plan))
        folder, limit = TRIAL, TRIAL_CAP
    else:
        spec = registration(plan)
        if launch29.read(REGISTRATION) != spec:
            raise ValueError("0.32 正式登记不符")
        folder = FOLDER
        limit = round(launch30.TOTAL - sum(spec["previousSpend"].values()), 10)
    if (
        limit <= 0
        or round(sum(spec["previousSpend"].values()) + limit, 8) > launch30.TOTAL
    ):
        raise ValueError("超出累计预算")
    print(spec["stage"], "累计上限", launch30.TOTAL, "本轮上限", limit, flush=True)
    if not args.start_formal and not args.validate_live:
        return
    with launch21.exclusive(folder):
        if (folder / "PAUSE").exists():
            raise ValueError("已暂停")
        manifest = folder / "manifest.json"
        if manifest.exists() and launch29.read(manifest) != spec:
            raise ValueError("登记变化，不可接写")
        if not manifest.exists():
            manifest.write_text(json.dumps(spec, ensure_ascii=False, indent=2), "utf8")
        keys = routes16.credentials({route["service"] for route in plan["models"]})

        def submit(route, body):
            return routes16.submit(route, body, keys[route["service"]])

        runtime = dict(
            plan,
            models=[
                dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]
            ],
        )
        original = launch21.STAGES["formal"]
        try:
            if args.validate_live:
                launch21.STAGES["formal"] = ([spec["seed"]], TRIAL_DAYS)
            launch28.run(
                runtime,
                spec,
                limit,
                submit,
                folder=folder,
                session_type=session33.ContinuingSession,
                settings=SETTINGS,
            )
        finally:
            launch21.STAGES["formal"] = original


if __name__ == "__main__":
    main()
