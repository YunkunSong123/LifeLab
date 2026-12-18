"""Paired, scene-level exploratory statistics from behavior_report30 CSV outputs."""

import csv
import json
from collections import Counter

import numpy as np

from .behavior30 import LABELS
from .behavior_report30 import OUT


def load(name):
    with (OUT / name).open(encoding="utf-8-sig", newline="") as f:
        return {
            (row["model"], int(row["case"]), row["arm"]): row
            for row in csv.DictReader(f)
        }


def market(data):
    # Treat a malformed first answer as no executable order; keep all 100 pairs.
    a = np.array(
        [
            [[int(data[model, i, arm]["ate"] or 0) for arm in "AB"] for i in range(20)]
            for model in LABELS
        ]
    )
    differences = a[:, :, 1] - a[:, :, 0]
    counts = Counter({0: 1})
    for d in differences.sum(axis=0):
        next_counts = Counter()
        for key, value in counts.items():
            next_counts[key + int(d)] += value
            next_counts[key - int(d)] += value
        counts = next_counts
    extreme = sum(
        value for key, value in counts.items() if abs(key) >= abs(differences.sum())
    )
    # Resample distinct historical contexts within each of the two stock strata.
    scene = differences.mean(axis=0)
    boot = sum(
        np.random.default_rng(301218 + i).choice(scene[i::2], (50000, 10)).mean(axis=1)
        / 2
        for i in (0, 1)
    )
    return {
        "各模型两组有效订餐并吃到": dict(
            zip(LABELS, a.sum(axis=1).tolist(), strict=True)
        ),
        "总数": a.sum(axis=(0, 1)).tolist(),
        "无待售库存": a[:, 0::2].sum(axis=(0, 1)).tolist(),
        "有待售库存": a[:, 1::2].sum(axis=(0, 1)).tolist(),
        "从无到有": int((differences == 1).sum()),
        "从有到无": int((differences == -1).sum()),
        "场景符号翻转双侧p": extreme / sum(counts.values()),
        "按库存分层的场景自助法95%区间": np.quantile(boot, [0.025, 0.975]).tolist(),
    }


def social(data):
    return {
        model: {
            "有效": sum(
                int(data[model, i, arm]["valid"]) for i in range(24, 28) for arm in "AB"
            ),
            "按意愿完成": sum(
                int(data[model, i, "B"]["targetDone"] or 0) for i in range(24, 28)
            ),
            "指定意愿选首项": sum(
                int(data[model, i, "B"]["first"]) for i in range(24, 28)
            ),
        }
        for model in LABELS
    }


if __name__ == "__main__":
    base = load("decisions.csv")
    retest = load("retest.csv")
    retry = load("retry.csv")
    reverse = load("order.csv")
    assert set(retry) == {k for k, v in retest.items() if v["valid"] == "0"}
    assert set(reverse) == set(retest)
    result = {
        "晚市": market(base),
        "指定职业并实际开工": {
            m: sum(int(base[m, i, "B"]["targetDone"] or 0) for i in range(20, 24))
            for m in LABELS
        },
        "初测": social(base),
        "复测": social(retest),
        "复测含一次重试": social(retest | retry),
        "倒序": social(reverse),
    }
    (OUT / "stats.json").write_bytes(
        json.dumps(result, ensure_ascii=False, indent=2).encode()
    )
    print(result)
