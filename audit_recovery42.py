"""Exercise two late interventions from local rule-only snapshots. No model traffic."""

import gzip
import json
from pathlib import Path

from town import engine

OUT = Path(__file__).resolve().parent / "output/audit42"


def check(case):
    seed = case["seed"]
    day = case["checkpoint"]
    with gzip.open(OUT / f"risk-{seed}-{day}.json.gz", "rt", encoding="utf8") as f:
        world = json.load(f)
    if world["mode"] != "规则" or world["seed"] != seed or world["day"] != day:
        raise ValueError("错误的离线规则快照")
    first_loss = None
    zero = shifts = grants = 0
    for current in range(day + 1, case["end"] + 1):
        engine.advance(world)
        founders = world["history"][-1]["founders"]
        if founders < world["initial"] and first_loss is None:
            first_loss = current
        for person in world["people"]:
            if person["alive"] and person["born"] < current:
                zero += int(person["meals"] == 0)
                shifts += int(bool(person.get("careShift42") and person["hours"]))
        grants += sum(
            value for _, _, value, name in world["ledger"] if name == "晚市首份补差"
        )
    result = {
        "seed": seed,
        "checkpoint": day,
        "end": case["end"],
        "foundersRemaining": founders,
        "firstFounderLoss": first_loss,
        "zeroMeals": zero,
        "careShifts": shifts,
        "foodGrant": grants,
    }
    if result != case:
        raise ValueError(f"延迟介入校验不一致 {result}")
    print(result, flush=True)


if __name__ == "__main__":
    for scenario in json.loads((OUT / "diagnosis.json").read_text("utf8"))[
        "lateIntervention"
    ]:
        check(scenario)
