"""Thirty-day fiscal comparison with a two-day offline rehearsal. No network unless explicitly launched as live."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor

from . import admit21, batch21, engine, launch21, meter21, routes16, survival26
from .policy import fingerprint

SEED = 270701
DAYS = 30
LIMIT = 15.0
ARMS = {1: "劳动与照护分红", 2: "平均分红"}
ROOT = admit21.ROOT


def specification(plan, live):
    original = launch21.specification("pilot", plan)
    original["stage"] = "compare27" if live else "offline27"
    original["assignments"] = {
        str(SEED): batch21.AgentSession(100, SEED, plan=plan).routes
    }
    original.update(
        arms=list(ARMS.values()),
        days=DAYS if live else 2,
        settings=[initial(i)["cfg"] for i in ARMS],
        budget=LIMIT,
        exchange=plan["exchange_assumption"],
        endpoints={k: v[0] for k, v in routes16.SERVICES.items()},
        order=[
            [1, 2] if day % 2 else [2, 1] for day in range(1, (DAYS if live else 2) + 1)
        ],
        outcomes=[
            "零餐人日",
            "有效工作窗口中主动不参与占比",
            "食材供给与有效需求",
            "实际工作人日与零产出工作人日",
            "未售损耗与未使用服务",
            "资产基尼和前一成资产占比",
            "累计死亡与欠租",
            "财政分红",
            "系统回退",
        ],
    )
    for name in (
        "work25",
        "survival26",
        "living27",
        "report27",
        "compare27",
        "launch21",
    ):
        original["source"][name] = fingerprint(
            (ROOT / "town" / (name + ".py")).read_text("utf8")
        )
    return original


def advance(world, arm, plan, pool, meter):
    def send(key, model, messages):
        return meter(f"{arm}/{key}", model, messages)

    session = survival26.SurvivalSession(world, plan, pool, send)
    engine.advance(world, decisions=session)
    world["history"].clear()
    return session.log


def initial(arm):
    return engine.create(
        100, SEED, {"survival26": True, "living27": True, "equalRebate27": arm == 2}
    )


def prior_spend():
    import sqlite3
    from contextlib import closing

    total = 0
    for stage in ("formal25", "formal26"):
        folder = ROOT / "runs" / stage
        if not (folder / "PAUSE").is_file():
            raise ValueError("旧实验未暂停")
        with closing(
            sqlite3.connect((folder / "study.sqlite").as_uri() + "?mode=ro", uri=True)
        ) as db:
            spent, pending = db.execute(
                "SELECT sum(fee),count(*)-count(reply) FROM calls"
            ).fetchone()
            if pending:
                raise ValueError("旧实验尚有在途请求")
            total += spent
    if total + LIMIT > 450:
        raise ValueError("超过累计预算")
    return total


def verify(journal, plan, spec):
    from .compare25 import frame

    def blocked(*args):
        raise ValueError("回放禁止联网")

    journal.db.execute("PRAGMA query_only=ON")
    meter = meter21.Meter(journal, plan, LIMIT, blocked, True)
    count = 0
    with ThreadPoolExecutor(8) as pool:
        for arm in ARMS:
            world = initial(arm)
            for day in range(spec["days"] + 1):
                log = advance(world, arm, plan, pool, meter) if day else {}
                expected, records = frame(journal.db, arm, day)
                if fingerprint([world, log]) != fingerprint([expected, records]):
                    raise ValueError(f"{arm}组第{day}天回放不一致")
                count += sum(len(row["attempts"]) for row in log.values())
    if count != journal.db.execute("SELECT count(*) FROM calls").fetchone()[0]:
        raise ValueError("回执不齐")
    return count


def run(journal, plan, spec, folder, live):
    submit = launch21.simulated
    if live:
        if not admit21.report()["通过"]:
            raise ValueError("准入未通过")
        print("旧实验估算", prior_spend(), flush=True)
        keys = routes16.credentials({r["service"] for r in plan["models"]})

        def submit(route, body):
            return routes16.submit(route, body, keys[route["service"]])

    meter = meter21.Meter(journal, plan, LIMIT, submit, not live)
    worlds = {}
    for arm in ARMS:
        worlds[arm] = journal.latest(arm)
        if worlds[arm] is None:
            worlds[arm] = initial(arm)
            journal.checkpoint(arm, worlds[arm], {}, {})
    with ThreadPoolExecutor(16) as pool:
        for day, order in enumerate(spec["order"], 1):
            for arm in order:
                w = worlds[arm]
                if w["day"] >= day:
                    continue
                if (folder / "PAUSE").exists():
                    raise ValueError("按日暂停")
                log = advance(w, arm, plan, pool, meter)
                journal.checkpoint(arm, w, log, {})
                print(ARMS[arm], day, len(log), round(meter.spent, 5), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode", choices=("offline", "live", "verify"), nargs="?", default="offline"
    )
    args = parser.parse_args()
    live = args.mode != "offline"
    plan = admit21.plan21()
    spec = specification(plan, live)
    folder = ROOT / "runs" / spec["stage"]
    if live:
        proof = json.loads((ROOT / "runs/offline27/verified.json").read_text("utf8"))
        if proof["spec"] != fingerprint(specification(plan, False)) or proof[
            "registered"
        ] != fingerprint(spec):
            raise ValueError("先通过离线回放")
    if args.mode == "verify" and not (folder / "study.sqlite").exists():
        raise ValueError("无存档")
    with launch21.exclusive(folder):
        journal = meter21.Journal(folder / "study.sqlite", spec)
        try:
            (folder / "manifest.json").write_text(
                json.dumps(spec, ensure_ascii=False, indent=2), "utf8"
            )
            if args.mode != "verify":
                run(journal, plan, spec, folder, live)
            requests = verify(journal, plan, spec)
            result = {
                "spec": fingerprint(spec),
                "registered": fingerprint(specification(plan, True)),
                "requests": requests,
            }
            (folder / "verified.json").write_text(json.dumps(result, indent=2), "utf8")
            print(result)
            if live:
                from .report27 import report

                report(journal.db, folder)
        finally:
            journal.db.close()


if __name__ == "__main__":
    main()
