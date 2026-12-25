"""A separate direct-only test of menu wording, order and response consistency."""

import argparse
import hashlib
from pathlib import Path
from unittest.mock import patch

from .. import admit21, launch21, launch29, launch40, policy, routes16
from ..v45 import probe
from ..v46 import low, study as paired
from . import cases, menu

FOLDER = launch21.ROOT / "runs" / "menu47"
OUTPUT = launch21.ROOT / "output" / "menu47"
CAP = 2.5
PREVIOUS = {
    paired.FOLDER: "2c924efef1f7c3bdf26e9655e4a766bc4480de6678f539f207e4eb427cf5f0b3",
    low.FOLDER: "deff8761b97050a13889cfaec7f62d24279c84e207e317457c986b9906d21a71",
}


def prepare(plan):
    with patch.dict(paired.PREVIOUS, PREVIOUS):
        previous = paired.previous_cost(plan)
    if round(800 - sum(previous.values()), 10) != 523.29491108:
        raise ValueError("历史费用未完整计入")
    sources = launch29.read(paired.FOLDER / "manifest.json")["sources"]
    for name, digest in sources.items():
        if hashlib.sha256((launch21.ROOT / name).read_bytes()).hexdigest() != digest:
            raise ValueError("对照依赖变化 " + name)
    for file in (Path(__file__), Path(menu.__file__), Path(cases.__file__), Path(__file__).with_name("__init__.py")):
        sources[file.relative_to(launch21.ROOT).as_posix()] = hashlib.sha256(file.read_bytes()).hexdigest()
    tasks = cases.generate(plan)
    routes = {r["model"]: dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]}
    if any(r["thinking"] or r["max_tokens"] != 256 for r in routes.values()):
        raise ValueError("只允许直接回答")
    jobs = [(q.key, routes[q.model], q, policy.fingerprint(routes16.payload(routes[q.model], q.messages)))
            for q in tasks]
    spec = {
        "stage": FOLDER.name, "sources": sources, "base": probe.CONTROL, "count": len(jobs),
        "previousSpend": previous, "combinedLimit": 800, "cap": CAP,
        "models": plan["models"], "exchange": plan["exchange_assumption"],
        "worldSeeds": list(cases.SEEDS), "shuffle": 470313,
        "variants": list(menu.VARIANTS), "orders": list(cases.ORDERS),
        "questions": policy.fingerprint([(key, digest) for key, _, _, digest in jobs]),
        "outcomes": [
            "matched original, duplicate and single-list reversal for work and leisure",
            "absolute changes, excess over duplicate, first answer validity, missing leisure",
            "joint one-place rotation, first rank, concentration, explicit passes",
            "common complete comparisons across variants, separate seed checks",
        ],
    }
    launch40.budget(spec)
    return spec, jobs


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    runtime = dict(plan, models=[dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]])
    spec, jobs = prepare(plan)
    print("直接回答题数", len(jobs), "预算", spec["cap"], spec["questions"], flush=True)
    if not (args.live or args.verify):
        return
    if args.verify and not (FOLDER / "study.sqlite").exists():
        raise ValueError("缺少回执")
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
