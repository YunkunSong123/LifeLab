"""Fresh formal 0.29 towns. Previous paid runs only contribute to accounting."""

import argparse
import json
import sqlite3
from contextlib import closing

from . import admit21, crisis29, launch21, launch28, policy, routes16, shocks

ROOT = launch21.ROOT
FOLDER = ROOT / "runs/formal29"
REGISTRATION = ROOT / "plan/formal29.json"
TOTAL = 500
PRIOR = ("formal25", "formal26", "compare27", "formal27", "formal28")


def read(path):
    return json.loads(path.read_text("utf8"))


def retired37():
    raise RuntimeError("Historical run unavailable in the offline distribution")


def previous():
    raise RuntimeError("Historical run unavailable in the offline distribution")


def specification(plan):
    spec = launch28.specification(plan)
    prior = read(launch28.REGISTRATION)
    for key in ("models", "assignments", "defaults", "days", "exchange", "endpoints"):
        if spec[key] != prior[key]:
            raise ValueError("历史对照条件改变 " + key)
    spec.update(
        stage="formal29",
        settings=crisis29.SETTINGS,
        combinedLimit=TOTAL,
        previousSpend=previous(),
        trial=prior["trial"],
        majorEvents=sorted(shocks.MAJOR),
        sharedCooldown=shocks.COOLDOWN_DAYS,
    )
    from . import letters29

    spec["socialAmendment"] = dict(
        letters29.amendment(),
        wordLimit=letters29.WORD_LIMIT,
        maxTokens=letters29.SOCIAL_TOKENS,
    )
    for name in (
        "crisis29",
        "relief29",
        "launch29",
        "screen16",
        "admit21",
        "letters29",
    ):
        spec["source"][name] = policy.fingerprint(
            (ROOT / "town" / (name + ".py")).read_text("utf8")
        )
    return spec


def check(plan):
    spec = specification(plan)
    if spec != read(REGISTRATION) or not admit21.report()["通过"]:
        raise ValueError("协议或模型准入不符")
    if (FOLDER / "manifest.json").exists() and read(FOLDER / "manifest.json") != spec:
        raise ValueError("已有实验登记不同")
    limit = round(TOTAL - sum(spec["previousSpend"].values()), 10)
    if not 0 < limit <= TOTAL:
        raise ValueError("已达累计上限")
    return spec, limit


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-formal", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec, limit = check(plan)
    print("0.29 累计上限", TOTAL, "本轮上限", limit, flush=True)
    if not args.start_formal:
        return
    with launch21.exclusive(FOLDER):
        keys = routes16.credentials({route["service"] for route in plan["models"]})

        def submit(route, body):
            return routes16.submit(route, body, keys[route["service"]])

        manifest = FOLDER / "manifest.json"
        if not manifest.exists():
            manifest.write_bytes(REGISTRATION.read_bytes())
        launch28.run(
            plan,
            spec,
            limit,
            submit,
            folder=FOLDER,
            session_type=crisis29.Session,
            settings=crisis29.SETTINGS,
        )


if __name__ == "__main__":
    main()
