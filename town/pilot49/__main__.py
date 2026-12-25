"""Isolated direct-response diagnostic. No provider calls unless --live is specified."""

import argparse
import hashlib
from pathlib import Path
from unittest.mock import patch

from .. import admit21, launch21, launch29, launch40, launch44, policy, routes16
from ..v45 import probe
from ..v46 import study as paired
from ..v48c import recovery
from ..v49 import offline
from . import cases

ROOT = launch21.ROOT
FOLDER = ROOT / "runs" / "pilot49"
OUTPUT = ROOT / "output" / "pilot49"
PRIOR = "e6a0009321e40b3a2cde4191ed14e8c430768cddb6742f4460a7f5092491014f"


def base(plan):
    spec = offline.candidate()
    old = launch29.read(recovery.REGISTRATION)
    if (
        launch29.read(recovery.FOLDER / "manifest.json") != old
        or launch40.database_hash(recovery.FOLDER) != PRIOR
        or plan["models"] != spec["models"]
        or launch44.SETTINGS != spec["settings"]
        or any(r["thinking"] for r in plan["models"])
    ):
        raise ValueError("既有实验、模型或条件变化")
    launch40.verify_archive(recovery.FOLDER / "town-source.zip", old)
    count, spent = launch40.ledger(recovery.FOLDER, old, {1: 37, 2: 0})
    if (count, spent) != (19460, 13.235757048):
        raise ValueError("旧库回执或费用不符")
    spec["previousSpend"][recovery.FOLDER.name] = spent
    spec["predecessor"] = policy.fingerprint(old)
    spec["stopped48c"] = {"database": PRIOR, "world1": 37, "retainedInOldLedger": count}
    spec.pop("retry48c")
    spec["decisionProtocol"]["singleInvitationRetry"] = "explicit rows on retry only"
    for folder in (ROOT / "town/v48d", Path(__file__).parent):
        for path in sorted(folder.glob("*.py")):
            name = f"{folder.name}/{path.stem}"
            spec["source"][name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return spec


def prepare(plan):
    spec = base(plan)
    runtime = dict(
        plan, models=[dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]]
    )
    routes = {r["model"]: r for r in runtime["models"]}
    tasks = cases.generate(runtime)
    queue = []
    for task in tasks:
        route = routes[task.model]
        digest = policy.fingerprint(routes16.payload(route, task.messages))
        queue.append((task.key, route, task, digest))
    manifest = {
        "stage": FOLDER.name,
        "previousSpend": spec["previousSpend"],
        "combinedLimit": 800,
        "cap": 2.0,
        "models": spec["models"],
        "exchange": plan["exchange_assumption"],
        "sources": {f"town/{name}.py": v for name, v in spec["source"].items()},
        "control": spec["predecessor"],
        "ledger": PRIOR,
        "questions": policy.fingerprint([(key, digest) for key, _, _, digest in queue]),
        "count": len(queue),
        "seed": cases.SEED,
        "sample": cases.SAMPLE,
        "work": "paired old/new, base, repeat, reversed jobs, energy=40, both endpoints concrete jobs",
        "reply": "six failed single invitations, one original retry and three candidate replications",
        "checks": {
            "workValidityMin": 0.95,
            "perModelMin": 0.90,
            "maxAddedFirstRate": 0.10,
            "maxAddedReverseExcess": 0.10,
            "replyCasesRequired": len(cases.MISSES) * len(routes),
        },
    }
    launch40.budget(manifest)
    return manifest, runtime, queue


def run(plan, live=False, verify=False):
    manifest, runtime, queue = prepare(plan)
    print(
        "题目", len(queue), "费用上限", manifest["cap"], "指纹", manifest["questions"], flush=True
    )
    if not live and not verify:
        return
    if verify and not (FOLDER / "study.sqlite").is_file():
        raise ValueError("缺少回执")
    with (
        launch21.exclusive(FOLDER),
        patch.object(paired, "FOLDER", FOLDER),
        patch.object(paired, "OUTPUT", OUTPUT),
        patch.object(probe, "FOLDER", FOLDER),
    ):
        paired.archive(manifest)
        if live:
            probe.dispatch(runtime, manifest, [task for _, _, task, _ in queue])
        paired.verify(runtime, manifest, queue)
        return launch29.read(FOLDER / "verified.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    run(admit21.plan21(), args.live, args.verify)


if __name__ == "__main__":
    main()
