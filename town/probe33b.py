"""Paired format diagnostics, same drafts and original actors as probe33."""

import argparse
import random

from . import (
    admit21,
    launch29,
    launch30,
    policy,
    probe31,
    probe32,
    probe33,
    report31,
    review33,
)

FOLDER = probe32.ROOT / "runs/probe33b"
FORMATS = {"compact": review33.compact, "lines": review33.lines}


def specification(plan):
    base, records, n, fee = report31.read(probe33.FOLDER)
    probe32.reconstruct(base, records, probe33.evaluate)
    if (
        base["parent"] != policy.fingerprint(launch29.read(launch30.REGISTRATION))
        or plan["models"] != base["routes"]
    ):
        raise ValueError("确认对照来源不同")
    jobs = [
        [m, i, version, arm] for m, i, _, arm in base["jobs"] for version in FORMATS
    ]
    random.Random(331219).shuffle(jobs)
    return dict(
        base,
        stage="probe33b",
        limit=round(base["limit"] - fee, 10),
        jobs=jobs,
        previous={"count": n, "cost": fee, "manifest": policy.fingerprint(base)},
        source={
            k: policy.fingerprint(
                (probe32.ROOT / "town" / (k + ".py")).read_text("utf8")
            )
            for k in (
                "confirm33",
                "review33",
                "probe33",
                "probe33b",
                "probe31",
                "probe32",
            )
        },
        criteria=base["criteria"]
        + "比较两种呈现，优先降低冲突获批的次数，同时报告相符误撤、原始错误草稿放行与各模型最差表现。探索性复测。",
    )


def evaluate(case, job, fetch):
    return probe33.evaluate(case, job, fetch, FORMATS[job[2]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec = specification(plan)
    print(policy.fingerprint(spec), len(spec["jobs"]), spec["limit"], flush=True)
    if args.live:
        probe31.run(plan, spec, FOLDER, evaluate)
