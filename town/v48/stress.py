"""Exercise 1,080 days of placement volume without inventing any model responses."""

import json
import random
from collections import defaultdict

from .balance import allocate
from .study import OUTPUT


def stats(counts, kind):
    cells = [
        row
        for model in counts.values()
        for items in model[kind].values()
        for item, row in items.items()
        if kind == "leisure" or item.startswith("job")
    ]
    gaps = [max(row) - min(row) for row in cells]
    return {
        "cells": len(cells),
        "offers": sum(map(sum, cells)),
        "minOffersPerCell": min(map(sum, cells)),
        "withinOne": sum(gap <= 1 for gap in gaps),
        "maxGap": max(gaps),
        "meanGap": sum(gaps) / len(gaps),
    }


def main():
    # Resample eligible sets, not answers. Ignore all retries and all old ranks.
    menus = defaultdict(list)
    for path in sorted((OUTPUT / "offline").glob("*/逐次顺序.jsonl")):
        with path.open(encoding="utf8") as stream:
            for line in stream:
                row = json.loads(line)
                if row["key"].endswith("/work/1"):
                    menus[row["model"]].append(
                        {
                            kind: sorted(item for item, _ in order)
                            for kind, order in row["order"].items()
                        }
                    )
    if len(menus) != 5 or any(len(group) != 120 for group in menus.values()):
        raise ValueError("请先完成两组离线验证")
    seed = 480108
    sample = random.Random(seed)
    shuffle = random.Random(seed + 1)
    balanced, original = {}, {}
    for day in range(1, 1081):
        for index, (model, group) in enumerate(sorted(menus.items())):
            for actor in range(index * 20, index * 20 + 20):
                key = f"{seed}/{day}/{actor}/work"
                for kind, items in sample.choice(group).items():
                    allocate(balanced, key, model, kind, items)
                    size = len(items)
                    cells = (
                        original.setdefault(model, {})
                        .setdefault(kind, {})
                        .setdefault(str(size), {})
                    )
                    for rank, item in enumerate(shuffle.sample(items, size)):
                        cells.setdefault(item, [0] * size)[rank] += 1
    result = {"draws": 108000, "seed": seed, "synthetic": True}
    for kind in ("work", "leisure"):
        before, after = stats(original, kind), stats(balanced, kind)
        if before["offers"] != after["offers"] or after["meanGap"] >= before["meanGap"]:
            raise ValueError("可选总数变化或未改善位置分布")
        result[kind] = {"random": before, "balanced": after}
    (OUTPUT / "stress.json").write_text(json.dumps(result, indent=2), "utf8")
    print(result)


if __name__ == "__main__":
    main()
