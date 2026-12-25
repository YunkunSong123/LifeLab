"""Pre-registered follow-up with a compact display, keeping actors, tasks and ordering."""

import argparse
import random

from . import admit21, policy, probe31, report31

FOLDER = probe31.ROOT / "runs/probe31b"


def spec_for(plan):
    base, records, count, fee = report31.read()
    report31.reconstruct(base, records)
    if base["routes"] != plan["models"] or base["stage"] != "probe31":
        raise ValueError("原诊断模型或账目变更")
    trials = [
        [model, i, "plain", arm]
        for model, i, method, arm in base["jobs"]
        if method == "split"
    ]
    random.Random(311219).shuffle(trials)
    return dict(
        base,
        stage="probe31b",
        source={
            name: policy.fingerprint(
                (probe31.ROOT / "town" / (name + ".py")).read_text("utf8")
            )
            for name in ("choice31", "plain31", "probe31", "probe31b")
        },
        limit=round(probe31.LIMIT - fee, 10),
        prior={"calls": count, "fee": fee, "manifest": policy.fingerprint(base)},
        jobs=trials,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    plan = admit21.plan21()
    spec = spec_for(plan)
    print(policy.fingerprint(spec), len(spec["jobs"]), spec["limit"], flush=True)
    if parser.parse_args().live:
        probe31.run(plan, spec, FOLDER)
