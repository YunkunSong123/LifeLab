"""Exploratory low-effort recheck on a fixed half-sample, under the same study cap."""

import argparse
import hashlib
import json
import random
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from .. import admit21, launch21, launch29, launch40, meter21, policy
from . import study, transport
from .transport import payload as default_payload

FOLDER = study.FOLDER.with_name("sensitivity46low")
OUTPUT = study.OUTPUT / "low"
ACTORS = [71, 7, 11, 30, 85, 33, 97, 39]
SHUFFLE = 460223


def payload(route, messages):
    if route["model"] != transport.GRANITE or not route["thinking"]:
        raise ValueError("仅提供 Granite 低推理档")
    body = default_payload(route, messages)
    body["reasoning"] = {"effort": "low"}
    return body


def prepare(plan):
    parent, queue = study.prepare(plan)
    proof = launch29.read(study.FOLDER / "verified.json")
    results = launch29.read(study.OUTPUT / "results.json")
    if (policy.fingerprint(parent) != proof["manifest"]
            or policy.fingerprint(results) != proof["results"]
            or launch40.database_hash(study.FOLDER) != proof["database"]):
        raise ValueError("主测回执变化")
    uri = (study.FOLDER / "study.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        calls, fee = db.execute("SELECT count(reply),sum(fee) FROM calls").fetchone()
    if calls != proof["calls"] or round(fee, 10) != proof["cost"]:
        raise ValueError("主测计费异常")
    treatment = [r for r in results if r["model"] == "Granite" and r["thinking"]]
    if sum(r["truncated"] for r in treatment) <= len(treatment) / 2:
        raise ValueError("默认档没有大面积截断，不触发额外诊断")
    jobs = []
    for key, route, item, _ in queue:
        if route["model"] == transport.GRANITE and route["thinking"] and item.actor in ACTORS:
            digest = policy.fingerprint(payload(route, item.form.messages))
            jobs.append((key, route, item, digest))
    if len(jobs) != len(ACTORS) * 15:
        raise ValueError("复测题数不符")
    random.Random(SHUFFLE).shuffle(jobs)
    source = Path(__file__)
    parent["sources"][source.relative_to(launch21.ROOT).as_posix()] = hashlib.sha256(
        source.read_bytes()
    ).hexdigest()
    parent["previousSpend"][study.FOLDER.name] = proof["cost"]
    parent.update(
        stage=FOLDER.name, previousDatabase=proof["database"], count=len(jobs), sample=len(ACTORS),
        cap=round(study.CAP - proof["cost"], 10), shuffle=SHUFFLE,
        questions=policy.fingerprint([(k, digest) for k, _, _, digest in jobs]),
        treatment="Granite low, same model and maximum output; first eight sampled profiles",
        actors=ACTORS,
    )
    launch40.budget(parent)
    return parent, jobs


def run(plan, spec, jobs):
    if (FOLDER / "PAUSE").exists() or (FOLDER / "verified.json").exists():
        raise ValueError("复测已暂停或完成")
    journal = meter21.Journal(FOLDER / "study.sqlite", spec)
    with closing(journal.db), transport.meter_payloads():
        meter = transport.Meter(journal, plan, launch40.budget(spec), transport.sender(plan))

        def send(job):
            key, route, item, _ = job
            if (FOLDER / "PAUSE").exists():
                meter.fail("已暂停")
            meter(key, route["model"], item.form.messages)

        send(jobs[0])
        with ThreadPoolExecutor(max_workers=8) as pool:
            for index, _ in enumerate(pool.map(send, jobs[1:]), 2):
                if index % 30 == 0:
                    print(index, "含预留", round(meter.spent, 6), flush=True)


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec, jobs = prepare(plan)
    print("低档复测", len(jobs), "共用剩余额度", spec["cap"], flush=True)
    if not (args.live or args.verify):
        return
    if args.verify and not (FOLDER / "study.sqlite").exists():
        raise ValueError("没有复测回执")
    with (
        launch21.exclusive(FOLDER), patch.object(transport, "payload", payload),
        patch.object(study, "FOLDER", FOLDER), patch.object(study, "OUTPUT", OUTPUT),
    ):
        study.archive(spec)
        if args.live:
            run(plan, spec, jobs)
        study.verify(plan, spec, jobs)


if __name__ == "__main__":
    main()
