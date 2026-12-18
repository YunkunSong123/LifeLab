"""Optional local token-length proxy. Requires tiktoken. No model endpoint."""

import json
import math
from collections import defaultdict
from statistics import mean

from .pilot import OUT
from .policy import MODELS

RATES = dict(
    zip(MODELS, ((0.02, 0.10), (0.04, 0.05), (0.05, 0.33), (0.10, 0.10), (0.08, 0.20)))
)


def estimate(messages):
    by_model = defaultdict(list)
    for row in messages:
        by_model[row["route"]].append(row["tokens"])
    inputs = {route: mean(values) for route, values in by_model.items()}
    summary = {}
    for output in (64, 80, 150):
        # Hold equal call counts across models at the daily maximum.
        fees = [
            129600 * (inputs[k] * x + output * y) / 1e6 * 7.2
            for k, (x, y) in RATES.items()
        ]
        credit = (fees[0] * 1.05 + sum(fees[1:]) * 1.055) * 1.10
        summary[output] = dict(
            tokenCost=round(sum(fees), 2),
            withFees=round(credit, 2),
            l4BreakEven=round(198 / (credit / 7.23472 - 2), 2),
        )
    ordered = sorted(row["tokens"] for row in messages)
    return dict(
        n=len(ordered),
        average=round(mean(ordered), 2),
        p95=ordered[math.ceil(len(ordered) * 0.95) - 1],
        max=max(ordered),
        means={k: round(v, 2) for k, v in inputs.items()},
        assumptions="o200k_base message content only, 648000 requests, output scenarios, FX 7.2",
        outputScenarios=summary,
    )


def main(out=OUT):
    import tiktoken

    enc = tiktoken.get_encoding("o200k_base")
    rows = []
    for line in (out / "fixture.jsonl").read_text("utf8").splitlines():
        row = json.loads(line)
        tokens = sum(len(enc.encode_ordinary(m["content"])) for m in row["messages"])
        day = int(row["key"].split("/")[1])
        rows.append(
            {
                "route": row["route"],
                "tokens": tokens,
                "day": day,
                "slot": row["key"].split("/")[-1],
            }
        )
    result = estimate(rows)
    if rows[-1]["day"] > 28:
        result["lastWeek"] = estimate([r for r in rows if r["day"] > 28])
        result["byWindow"] = {
            slot: round(mean(r["tokens"] for r in rows if r["slot"] == slot), 2)
            for slot in ("work", "market", "social")
        }
    (out / "tokens.json").write_text(json.dumps(result, indent=2), "utf8")
    print(result)


if __name__ == "__main__":
    main()
