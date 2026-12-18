"""Start the survival study with a separate journal and a shared spending ceiling."""

import argparse
import json
import sqlite3
from contextlib import closing

from . import admit21, launch21, routes16
from .meter21 import Journal, Meter
from .policy import fingerprint

ROOT = launch21.ROOT
FOLDER = ROOT / "runs" / "formal26"
REGISTRATION = ROOT / "plan" / "formal26.json"


def specification(plan):
    spec = launch21.informed_spec(plan)
    spec.update(
        stage="formal26",
        settings={"survival26": True},
        combinedLimit=450,
        exchange=plan["exchange_assumption"],
    )
    for name in ("survival26", "launch26"):
        spec["source"][name] = fingerprint(
            (ROOT / "town" / (name + ".py")).read_text("utf8")
        )
    return spec


def check(plan):
    spec = specification(plan)
    if spec != json.loads(REGISTRATION.read_text("utf8")):
        raise ValueError("生存实验与登记不符")
    if not admit21.report()["通过"]:
        raise ValueError("模型准入未通过")
    prior = ROOT / "runs" / "formal25"
    if not (prior / "PAUSE").exists():
        raise ValueError("旧实验须保持暂停")
    with closing(
        sqlite3.connect((prior / "study.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        old = json.loads(db.execute("select spec from meta").fetchone()[0])
        if old != json.loads((ROOT / "plan/formal25.json").read_text("utf8")):
            raise ValueError("原实验登记不符")
        for field in ("assignments", "models", "days", "defaults"):
            if old[field] != spec[field]:
                raise ValueError("原实验配置变化 " + field)
        spent, pending = db.execute(
            "select sum(fee),count(*)-count(reply) from calls"
        ).fetchone()
        if pending or spent is None:
            raise ValueError("原实验费用尚未结清")
    return spec, spec["combinedLimit"] - spent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-formal", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec, limit = check(plan)
    print("新版累计估算上限", round(limit, 6), flush=True)
    if not args.start_formal:
        return
    with launch21.exclusive(FOLDER):
        if (FOLDER / "PAUSE").exists():
            raise ValueError("生存实验已暂停")
        keys = routes16.credentials({route["service"] for route in plan["models"]})

        def submit(route, body):
            return routes16.submit(route, body, keys[route["service"]])

        journal = Journal(FOLDER / "study.sqlite", spec)
        with closing(journal.db):
            (FOLDER / "manifest.json").write_text(
                REGISTRATION.read_text("utf8"), "utf8"
            )
            meter = Meter(journal, plan, limit, submit)
            launch21.simulate(
                "formal", plan, journal, meter, work_info=True, survival=True
            )
            summary = launch21.summarize(journal, "formal", plan)
            summary.update(阶段="formal26", 协议摘要=fingerprint(spec))
            (FOLDER / "summary.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2), "utf8"
            )


if __name__ == "__main__":
    main()
