"""Two new formal towns, with a common fiscal rule and cumulative budget."""

import argparse
import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Lock

from . import admit21, compare27, engine, launch21, probes21, routes16
from .meter21 import Journal, Meter
from .policy import fingerprint

ROOT = launch21.ROOT
FOLDER = ROOT / "runs/formal27"
REGISTRATION = ROOT / "plan/formal27.json"
SETTINGS = {"survival26": True, "living27": True, "equalRebate27": True}


GLM = "THUDM/GLM-4-9B-0414"
GLM_INTERVAL = 0.75


class FormalMeter(Meter):
    """Pace GLM before reserving money. The normal 429 cooldown still applies."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.glm_gate = Lock()
        self.glm_next = 0.0

    def __call__(self, key, model, messages):
        if model == GLM and not self.offline:
            with self.glm_gate:
                with self.lock:
                    due = max(self.glm_next, self.next.get(model, 0))
                if self.stop.wait(max(0, due - time.monotonic())):
                    raise ValueError(self.error)
                self.glm_next = time.monotonic() + GLM_INTERVAL
        return super().__call__(key, model, messages)


def specification(plan):
    spec = launch21.informed_spec(plan)
    trial = compare27.specification(plan, True)
    spec.update(
        stage="formal27",
        settings=SETTINGS,
        combinedLimit=450,
        minimumInterval={GLM: GLM_INTERVAL},
        trial=fingerprint(trial),
        exchange=trial["exchange"],
        endpoints=trial["endpoints"],
    )
    for name in ("survival26", "living27", "launch27"):
        spec["source"][name] = fingerprint(
            (ROOT / "town" / (name + ".py")).read_text("utf8")
        )
    return spec


def check(plan):
    spec = specification(plan)
    if spec != json.loads(REGISTRATION.read_text("utf8")):
        raise ValueError("配置与登记不符")
    prior = json.loads((ROOT / "plan/formal26.json").read_text("utf8"))
    if any(
        prior[field] != spec[field]
        for field in ("assignments", "models", "days", "defaults")
    ):
        raise ValueError("种子、分配、模型或日程变化")
    if not admit21.report()["通过"]:
        raise ValueError("模型准入未通过")
    folder = ROOT / "runs/compare27"
    proof = json.loads((folder / "verified.json").read_text("utf8"))
    with closing(
        sqlite3.connect((folder / "study.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        manifest = json.loads(db.execute("SELECT spec FROM meta").fetchone()[0])
        if spec["trial"] != proof["spec"] or fingerprint(manifest) != spec["trial"]:
            raise ValueError("财政试验回放记录不匹配")
        if (
            manifest["settings"][1]
            != engine.create(100, compare27.SEED, SETTINGS)["cfg"]
        ):
            raise ValueError("平均组设置不符")
        days = dict(db.execute("select id,max(day) from frames group by id"))
        spent, calls, complete = db.execute(
            "select sum(fee),count(*),count(reply) from calls"
        ).fetchone()
        if days != {1: 30, 2: 30} or calls != complete or calls != proof["requests"]:
            raise ValueError("双镇短试未完整结算")
    limit = spec["combinedLimit"] - compare27.prior_spend() - spent
    return spec, limit


def initialize(journal, plan, meter, settings=SETTINGS):
    # Seed both day-zero checkpoints before using the existing resumable day loop.
    with ThreadPoolExecutor(16) as pool:
        for arm, seed in enumerate(launch21.STAGES["formal"][0], 1):
            world = journal.latest(arm)
            if world is not None:
                if world["seed"] != seed or any(
                    world["cfg"].get(k) != v for k, v in settings.items()
                ):
                    raise ValueError("存档与正式方案不符")
                continue
            world = engine.create(100, seed, settings)
            routes = launch21.batch21.AgentSession(100, seed, plan=plan).routes
            baseline = probes21.collect(world, routes, pool, meter)
            journal.checkpoint(arm, world, {}, baseline)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-formal", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec, limit = check(plan)
    print("本轮累计估算上限", limit, flush=True)
    if not args.start_formal:
        return
    with launch21.exclusive(FOLDER):
        if (FOLDER / "PAUSE").exists():
            raise ValueError("正式实验已暂停")
        keys = routes16.credentials({route["service"] for route in plan["models"]})

        def submit(route, body):
            return routes16.submit(route, body, keys[route["service"]])

        journal = Journal(FOLDER / "study.sqlite", spec)
        with closing(journal.db):
            (FOLDER / "manifest.json").write_text(
                REGISTRATION.read_text("utf8"), "utf8"
            )
            meter = FormalMeter(journal, plan, limit, submit)
            initialize(journal, plan, meter)
            launch21.simulate(
                "formal", plan, journal, meter, work_info=True, survival=True
            )
            summary = launch21.summarize(journal, "formal", plan)
            summary.update(阶段=spec["stage"], 协议摘要=fingerprint(spec))
            (FOLDER / "summary.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2), "utf8"
            )


if __name__ == "__main__":
    main()
