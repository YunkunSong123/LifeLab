"""Five natural days from a paused snapshot, isolated from both formal studies."""

import argparse
import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from . import (
    admit21,
    audit30,
    behavior30,
    engine,
    launch21,
    launch28,
    launch29,
    launch30,
    meter21,
    policy,
    routes16,
    server,
    session33,
    watch27,
)

FOLDER = launch30.ROOT / "runs/probe35c"
START, END = 86, 91
LIMIT = 9


def initial():
    with closing(behavior30.source()) as db:
        (frame,) = db.execute(
            "SELECT model FROM frames WHERE id=1 AND day=?", (START,)
        ).fetchone()
    world = server.unpack(frame)
    if world["day"] != START or len(world["people"]) != 100:
        raise ValueError("原始快照与预设不符")
    world["cfg"].update(launch30.SETTINGS)
    return world, hashlib.sha256(frame).hexdigest()


def previous(world):
    return {
        (p["id"], slot): receipt
        for p in world["people"]
        for slot, receipt in p.get("lastSettlement", {}).items()
    }


def run(plan, spec, submit):
    while not (FOLDER / "PAUSE").exists():
        journal = meter21.Journal(FOLDER / "study.sqlite", spec)
        with closing(journal.db):
            meter = launch28.ReliableMeter(journal, plan, LIMIT, submit)
            world = journal.latest(1) or initial()[0]
            last = previous(world)
            try:
                with ThreadPoolExecutor(16) as pool:
                    while world["day"] < END:
                        if (FOLDER / "PAUSE").exists():
                            return
                        started = time.monotonic()
                        session = session33.Session(world, plan, pool, meter)
                        engine.advance(world, decisions=session)
                        counts, errors = audit30.check_day(world, session.log, last)
                        if (
                            errors
                            or len(session.log) > 300
                            or any(
                                row["status"] != "valid" for row in session.log.values()
                            )
                        ):
                            raise ValueError(
                                f"第{world['day']}日未通过日检 {dict(errors)}"
                            )
                        world["decisionAudit"] = dict(counts)
                        journal.checkpoint(1, world, session.log, {})
                        print(
                            world["day"],
                            dict(counts),
                            round(meter.spent, 6),
                            round(time.monotonic() - started, 1),
                            flush=True,
                        )
                return
            except ValueError as exc:
                if str(exc) != launch28.NETWORK_STOP:
                    raise
                for (blob,) in journal.db.execute(
                    "SELECT reply FROM calls ORDER BY rowid DESC LIMIT 64"
                ):
                    call = server.unpack(blob) if blob else {"halt": True}
                    if call.get("halt") or (
                        call.get("error") and call["error"] not in watch27.TRANSIENT
                    ):
                        raise
        print("传输中断，30秒后从上个日界恢复", flush=True)
        time.sleep(30)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    parent, limit = launch30.check(plan)
    if launch30.FOLDER.exists() or limit < LIMIT:
        raise ValueError("正式阶段或余额不符合诊断条件")
    world, digest = initial()
    spec = {
        "stage": "probe35c",
        "parent": policy.fingerprint(parent),
        "origin": "formal29/W1",
        "seed": world["seed"],
        "snapshot": digest,
        "start": START,
        "end": END,
        "cap": LIMIT,
        "surveys": False,
        "instructionsAdded": False,
        "runner": policy.fingerprint(Path(__file__).read_text("utf8")),
    }
    print(spec, flush=True)
    if not args.live:
        return
    with launch21.exclusive(FOLDER):
        manifest = FOLDER / "manifest.json"
        if manifest.exists() and launch29.read(manifest) != spec:
            raise ValueError("诊断登记不一致")
        keys = routes16.credentials({route["service"] for route in plan["models"]})

        def submit(route, body):
            return routes16.submit(route, body, keys[route["service"]])

        if not manifest.exists():
            (FOLDER / "formal30-before.json").write_bytes(
                launch30.REGISTRATION.read_bytes()
            )
            (FOLDER / "launch30.py").write_bytes(Path(launch30.__file__).read_bytes())
            (FOLDER / "probe35.py").write_bytes(Path(__file__).read_bytes())
            manifest.write_text(json.dumps(spec, ensure_ascii=False, indent=2), "utf8")
        runtime_plan = dict(
            plan,
            models=[
                dict(route, input_reserve=routes16.SOCIAL_INPUT)
                for route in plan["models"]
            ],
        )
        run(runtime_plan, spec, submit)


if __name__ == "__main__":
    main()
