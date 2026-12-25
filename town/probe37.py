"""Isolated three-day check of the new rules, with the same residents as world one."""

import argparse
import json
from pathlib import Path

from . import (
    admit21,
    launch21,
    launch28,
    launch29,
    launch30,
    policy,
    routes16,
    session33,
)

FOLDER = launch30.ROOT / "runs/probe37"
CAP = 4


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    candidate = launch30.specification(plan)
    if (
        launch30.FOLDER.exists()
        or not admit21.report()["通过"]
        or sum(candidate["previousSpend"].values()) + CAP > launch30.TOTAL
    ):
        raise ValueError("正式阶段、模型准入或余额不符合验证条件")
    spec = {
        "stage": "probe37",
        "candidate": policy.fingerprint(candidate),
        "runner": policy.fingerprint(Path(__file__).read_text("utf8")),
        "seed": 210801,
        "start": 0,
        "end": 3,
        "days": 3,
        "cap": CAP,
    }
    print(spec, flush=True)
    if not args.live:
        return
    with launch21.exclusive(FOLDER):
        manifest = FOLDER / "manifest.json"
        if manifest.exists() and launch29.read(manifest) != spec:
            raise ValueError("验证登记已变化，不能接写")
        keys = routes16.credentials({route["service"] for route in plan["models"]})

        def submit(route, body):
            return routes16.submit(route, body, keys[route["service"]])

        if not manifest.exists():
            manifest.write_text(json.dumps(spec, indent=2), "utf8")
        runtime = dict(
            plan,
            models=[
                dict(route, input_reserve=routes16.SOCIAL_INPUT)
                for route in plan["models"]
            ],
        )
        # Restrict this standalone process only, after computing the full registration.
        original = launch21.STAGES["formal"]
        try:
            launch21.STAGES["formal"] = ([spec["seed"]], spec["end"])
            launch28.run(
                runtime,
                spec,
                CAP,
                submit,
                folder=FOLDER,
                session_type=session33.ContinuingSession,
                settings=launch30.SETTINGS,
            )
        finally:
            launch21.STAGES["formal"] = original


if __name__ == "__main__":
    main()
