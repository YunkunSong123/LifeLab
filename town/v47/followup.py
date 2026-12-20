"""Repeat the name arm with separated fields under the unused share of the cap."""

import argparse
import hashlib
import random
from pathlib import Path
from unittest.mock import patch

from .. import admit21, launch21, launch40, policy, routes16
from ..v45 import probe
from ..v46 import study as paired
from ..v46.report import verified
from . import grouped, study

FOLDER = study.FOLDER.with_name("menu47b")
OUTPUT = study.OUTPUT / "grouped"


def prepare(plan):
    spec, original = study.prepare(plan)
    rows, proof = verified(study.FOLDER, study.OUTPUT)
    if proof["manifest"] != policy.fingerprint(spec) or proof["count"] != len(original):
        raise ValueError("主测已变化")
    if not any(not x["valid"] and x["variant"] == "names" for x in rows):
        raise ValueError("没有名称题错误，不重复请求")
    tasks = grouped.tasks(original)
    random.Random(470315).shuffle(tasks)
    if len(tasks) != 800 or len({t.key for t in tasks}) != len(tasks):
        raise ValueError("分栏复测数量有误")
    routes = {r["model"]: dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]}
    jobs = [(q.key, routes[q.model], q, policy.fingerprint(routes16.payload(routes[q.model], q.messages)))
            for q in tasks]
    spec["previousSpend"][study.FOLDER.name] = proof["cost"]
    for file in (Path(__file__), Path(grouped.__file__)):
        spec["sources"][file.relative_to(launch21.ROOT).as_posix()] = hashlib.sha256(file.read_bytes()).hexdigest()
    spec.update(
        stage=FOLDER.name, previousDatabase=proof["database"], count=len(jobs), shuffle=470315,
        cap=round(study.CAP - proof["cost"], 10), variants=[grouped.VARIANT, grouped.CODE_CUE],
        questions=policy.fingerprint([(key, digest) for key, _, _, digest in jobs]),
    )
    launch40.budget(spec)
    return spec, jobs


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec, jobs = prepare(plan)
    print(len(jobs), "剩余上限", spec["cap"], flush=True)
    if not (args.live or args.verify):
        return
    if args.verify and not (FOLDER / "study.sqlite").exists():
        raise ValueError("复测尚无回执")
    runtime = dict(plan, models=[dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]])
    with (
        launch21.exclusive(FOLDER), patch.object(paired, "FOLDER", FOLDER),
        patch.object(paired, "OUTPUT", OUTPUT), patch.object(probe, "FOLDER", FOLDER),
    ):
        paired.archive(spec)
        if args.live:
            probe.dispatch(runtime, spec, [q for _, _, q, _ in jobs])
        paired.verify(runtime, spec, jobs)


if __name__ == "__main__":
    main()
