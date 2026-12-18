"""Repeat only the 40 social probes, unchanged aliases, subjects, order and intentions."""

import argparse
import json
import sqlite3
from contextlib import closing
from copy import deepcopy

from . import admit21, behavior30, cognition17, forms30, launch29, policy

FOLDER = behavior30.ROOT / "runs/behavior30b"


def prepare():
    original = launch29.read(behavior30.FOLDER / "manifest.json")
    spec = deepcopy(original)
    spec.update(stage="behavior30b", parent=policy.fingerprint(original))
    spec["requests"] = [row for row in spec["requests"] if "/social/" in row[0]]
    with closing(
        sqlite3.connect(
            (behavior30.FOLDER / "study.sqlite").as_uri() + "?mode=ro", uri=True
        )
    ) as db:
        n, done, spent = db.execute(
            "select count(*),count(reply),sum(fee) from calls"
        ).fetchone()
        assert n == done == len(original["requests"])
        spec["cap"] = round(behavior30.CAP - spent, 10)
    for case in spec["cases"]:
        if case["slot"] != "social":
            continue
        for arm in ("A", "B"):
            view = cognition17.Presentation(
                case[arm], case["mapping"], None, policy.UNLIMITED
            )
            obs = json.loads(case[arm][1]["content"])
            forms30.annotate(view, obs)
            case[arm][1]["content"] = policy.encode(obs)
    return spec


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    behavior30.run(admit21.plan21(), prepare(), args.live, folder=FOLDER)
