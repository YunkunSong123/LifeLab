"""Isolated seven-day comparison. No network unless explicitly launched as live."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor

from . import admit21, batch21, engine, launch21, meter21, routes16, server, work25
from .policy import fingerprint

SEED = 250701
DAYS = 7
LIMIT = 5.0
ARMS = {1: "原版", 2: "信息增强"}
ROOT = admit21.ROOT


def specification(plan, live):
    original = launch21.specification("pilot", plan)
    original["stage"] = "compare25" if live else "offline25"
    original["assignments"] = {
        str(SEED): batch21.AgentSession(100, SEED, plan=plan).routes
    }
    original.update(
        arms=list(ARMS.values()),
        days=DAYS,
        budget=LIMIT,
        exchange=plan["exchange_assumption"],
        endpoints={k: v[0] for k, v in routes16.SERVICES.items()},
        order=[[1, 2] if day % 2 else [2, 1] for day in range(1, DAYS + 1)],
        outcomes=[
            "零餐人日",
            "有效工作窗口中主动不参与占比",
            "食材供给与有效需求",
            "农业选择",
            "系统回退",
        ],
    )
    for name in ("work25", "compare25"):
        original["source"][name] = fingerprint(
            (ROOT / "town" / (name + ".py")).read_text("utf8")
        )
    return original


def advance(world, arm, plan, pool, meter):
    def send(key, model, messages):
        return meter(f"{arm}/{key}", model, messages)

    if arm == 2:
        session = work25.InformedSession(world, plan, pool, send)
    else:
        session = batch21.Session(100, SEED, plan, pool, send)
    engine.advance(world, decisions=session)
    if len(session.log) > 300 or any(
        sum(p["minutes"].values()) != 1440
        for p in world["people"]
        if p["alive"] and p["born"] != world["day"]
    ):
        raise ValueError("决策次数或日程异常")
    world["history"].clear()
    return session.log


def frame(db, arm, day):
    row = db.execute(
        "SELECT model,log FROM frames JOIN decisions USING(id,day) WHERE id=? AND day=?",
        (arm, day),
    ).fetchone()
    if not row:
        raise ValueError("缺少完整的七天记录")
    return tuple(server.unpack(blob) for blob in row)


def verify(journal, plan, live):
    journal.db.execute("PRAGMA query_only=ON")

    def blocked(*args):
        raise ValueError("禁止重放时发送请求")

    meter = meter21.Meter(journal, plan, LIMIT, blocked, True)
    checked = 0
    with ThreadPoolExecutor(8) as pool:
        for arm in ARMS:
            world = engine.create(100, SEED)
            for day in range(DAYS + 1):
                log = advance(world, arm, plan, pool, meter) if day else {}
                expected, records = frame(journal.db, arm, day)
                if fingerprint(world) != fingerprint(expected) or fingerprint(
                    log
                ) != fingerprint(records):
                    raise ValueError(f"第{arm}组第{day}天重放不一致")
                checked += sum(len(row["attempts"]) for row in log.values())
                if arm == 2 and not live:
                    control, baseline = frame(journal.db, 1, day)
                    if fingerprint(control) != fingerprint(world) or set(
                        baseline
                    ) != set(records):
                        raise ValueError("相同动作导致不同结算")
                    for key, record in records.items():
                        ref = baseline[key]
                        if (
                            record["mapping"] != ref["mapping"]
                            or record["result"] != ref["result"]
                        ):
                            raise ValueError("菜单编号或动作发生变化")
                        if not key.endswith("/work") and record != ref:
                            raise ValueError("非工作窗口受到改动")
    if checked != journal.db.execute("SELECT count(*) FROM calls").fetchone()[0]:
        raise ValueError("调用记录未对齐")
    return checked


def run(journal, plan, spec, folder, live):
    if live:
        if not admit21.report()["通过"]:
            raise ValueError("准入未通过")
        launch21.require_pilot(plan)
        keys = admit21.keys_for(plan["models"])

        def submit(route, body):
            return routes16.submit(route, body, keys[route["service"]])
    else:
        submit = launch21.simulated
    meter = meter21.Meter(journal, plan, LIMIT, submit, not live)
    worlds = {}
    for arm in ARMS:
        worlds[arm] = journal.latest(arm)
        if worlds[arm] is None:
            worlds[arm] = engine.create(100, SEED)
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
        "mode", nargs="?", choices=("offline", "live", "verify"), default="offline"
    )
    args = parser.parse_args()
    live = args.mode != "offline"
    plan = admit21.plan21()
    spec = specification(plan, live)
    folder = ROOT / "runs" / spec["stage"]
    if args.mode == "verify" and not (folder / "study.sqlite").is_file():
        raise ValueError("无真实对照存档")
    if live:
        proof = json.loads((ROOT / "runs/offline25/verified.json").read_text("utf8"))
        if proof["spec"] != fingerprint(specification(plan, False)):
            raise ValueError("先完成相同代码的离线对照")
    with launch21.exclusive(folder):
        journal = meter21.Journal(folder / "study.sqlite", spec)
        try:
            (folder / "manifest.json").write_text(
                json.dumps(spec, ensure_ascii=False, indent=2), "utf8"
            )
            if args.mode != "verify":
                run(journal, plan, spec, folder, live)
            n = verify(journal, plan, live)
            result = dict(spec=fingerprint(spec), requests=n, live=live)
            (folder / "verified.json").write_text(json.dumps(result, indent=2), "utf8")
            print(result)
        finally:
            journal.db.close()


if __name__ == "__main__":
    main()
