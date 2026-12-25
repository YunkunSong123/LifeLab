"""Sensitivity check: reverse only the displayed social actions, retaining aliases."""

import argparse
import json
import sqlite3
from contextlib import closing
from copy import deepcopy

from . import admit21, behavior30, launch29, policy, retest30, retry30

FOLDER = behavior30.ROOT / "runs/behavior30d"


def prepare():
    original = launch29.read(retest30.FOLDER / "manifest.json")
    spec = deepcopy(original)
    with closing(
        sqlite3.connect(
            (retry30.FOLDER / "study.sqlite").as_uri() + "?mode=ro", uri=True
        )
    ) as db:
        n, done, spent = db.execute(
            "select count(*),count(reply),sum(fee) from calls"
        ).fetchone()
        assert n == done == 6
    cap = launch29.read(retry30.FOLDER / "manifest.json")["cap"] - spent
    spec.update(
        stage="behavior30d", parent=policy.fingerprint(original), cap=round(cap, 10)
    )
    for c in spec["cases"]:
        if c["slot"] == "social":
            for arm in ("A", "B"):
                obs = json.loads(c[arm][1]["content"])
                obs["选项"].reverse()
                c[arm][1]["content"] = policy.encode(obs)
    return spec


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    behavior30.run(admit21.plan21(), prepare(), args.live, folder=FOLDER)
