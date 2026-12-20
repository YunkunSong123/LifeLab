"""Exploratory layout check using the remaining balance, never an extension of a world."""

import argparse
import hashlib
from pathlib import Path
from unittest.mock import patch

from .. import admit21, launch21, launch29, launch40, policy, routes16
from . import layout, probe

FOLDER = probe.FOLDER.with_name("position45b")
OUTPUT = probe.OUTPUT / "layout"
FIRST_DB = "89f17395db63540edd807466b0840207148b47f47cdf8e556477fbd36e42587e"
# All five work samples. For the cost-limited market recheck include both free
# routes and the two cheapest paid routes, preserving all twenty actors per route.
MARKET = {
    "Qwen/Qwen3-8B", "THUDM/GLM-4-9B-0414",
    "ibm-granite/granite-4.2-8b", probe.LLAMA,
}


def prepare(plan):
    spec, earlier = probe.prepare(plan)
    proof = launch29.read(probe.FOLDER / "verified.json")
    if (proof["manifest"] != policy.fingerprint(spec)
            or proof["database"] != FIRST_DB or launch40.database_hash(probe.FOLDER) != FIRST_DB
            or proof["cost"] != 0.747832896):
        raise ValueError("首次诊断的证据或费用不符")
    tasks = []
    for item in earlier:
        k, variant = item.key.rsplit("/", 1)
        if variant != "new" and not (variant in ("new0", "new1") and item.model in MARKET):
            continue
        form = layout.question(k, item.view.messages)
        if isinstance(form, layout.QuantityQuestion):
            if {code: amount for amount, code in form.aliases.items()} != item.view.mapping:
                raise ValueError("份数和交易不符")
        tasks.append(probe.Task(item.key, item.model, form.messages, item.view, form))
    if len(tasks) != 300:
        raise ValueError("复测数量不符")
    spec["previousSpend"][probe.FOLDER.name] = proof["cost"]
    spec["cap"] = round(spec["cap"] - proof["cost"], 10)
    launch40.budget(spec)
    spec["revision45"].update({
        name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
        for name in ("layout.py", "followup.py")
    })
    spec.update(
        stage=FOLDER.name, previousDatabase=FIRST_DB, count=len(tasks),
        questions=policy.fingerprint([(q.key, q.model, q.messages) for q in tasks]),
        outcomes=["work.firstValid", "work.firstChoice", "market.pick>0"],
        design="exploratory; same work states, per-row keys; day 3 market except "
               "Ministral, actual quantities, swapped first two rows",
    )
    return spec, tasks


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec, tasks = prepare(plan)
    print("复测题数", len(tasks), "上限", spec["cap"], flush=True)
    if not (args.live or args.verify):
        return
    if args.verify and not (FOLDER / "study.sqlite").exists():
        raise ValueError("无复测库")
    plan["models"] = [dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]]
    with (
        launch21.exclusive(FOLDER), layout.protocol(),
        patch.object(probe, "FOLDER", FOLDER), patch.object(probe, "OUTPUT", OUTPUT),
    ):
        probe.archive(spec)
        if args.live:
            probe.dispatch(plan, spec, tasks)
        probe.verify(plan, spec, tasks)


if __name__ == "__main__":
    main()
