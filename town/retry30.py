"""Retry invalid retest responses once, retaining the original answers separately."""

import argparse
import sqlite3
from contextlib import closing
from copy import deepcopy

from . import (
    admit21,
    behavior30,
    behavior_report30,
    cognition17,
    forms30,
    launch29,
    policy,
    retest30,
    server,
)

FOLDER = behavior30.ROOT / "runs/behavior30c"


def prepare():
    original = launch29.read(retest30.FOLDER / "manifest.json")
    spec = deepcopy(original)
    spec.update(
        stage="behavior30c", parent=policy.fingerprint(original), cases=[], requests=[]
    )
    with closing(
        sqlite3.connect(
            (retest30.FOLDER / "study.sqlite").as_uri() + "?mode=ro", uri=True
        )
    ) as db:
        n, done, spent = db.execute(
            "select count(*),count(reply),sum(fee) from calls"
        ).fetchone()
        assert n == done == len(original["requests"])
        spec["cap"] = round(original["cap"] - spent, 10)
        for key, model in original["requests"]:
            label, i, slot, arm = key.split("/")
            case = deepcopy(original["cases"][int(i)])
            call = server.unpack(
                db.execute("select reply from calls where k=?", (key,)).fetchone()[0]
            )
            if behavior_report30.decode(case, arm, call) is not None:
                continue
            view = cognition17.Presentation(
                case[arm], case["mapping"], None, policy.UNLIMITED
            )
            case[arm][0]["content"] += forms30.correction(view, call["raw"])
            case["original"] = key
            spec["requests"].append(
                [f"{label}/{len(spec['cases'])}/{slot}/{arm}", model]
            )
            spec["cases"].append(case)
    return spec


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    behavior30.run(admit21.plan21(), prepare(), args.live, folder=FOLDER)
