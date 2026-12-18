"""Rebuild two archived policy histories for day-720 paired tests."""

import json
from concurrent.futures import ProcessPoolExecutor

from . import engine
from .holdout import ARMS, SEEDS
from .report import ROOT, records

OUT = ROOT / "runs" / "audit12"
START = ROOT / "tmp" / "audit12"
TOWNS = SEEDS[:2]


def previous(seed):
    path = ROOT / "runs" / "holdout10" / f"daily-{seed}-half.csv"
    if not path.exists():
        path = ROOT / "results" / "holdout10" / path.name
    return list(records(path))


def check_day(s, expected):
    for k, field in (
        ("day", "day"),
        ("shock", "shock"),
        ("shockStart", "shockStart"),
        ("shockEnd", "shockEnd"),
    ):
        if str(s[k]) != expected[field]:
            raise ValueError((s["day"], k, "unmatched shock"))


def rebuild(seed):
    w = engine.legacy(100, seed, ARMS["half"])
    for item in previous(seed)[:720]:
        engine.advance(w)
        s = w["history"].pop()
        check_day(s, item)
        for k, col in (
            ("founderHappy", "living"),
            ("gini", "gini"),
            ("contracts", "employed"),
            ("publicCash", "fund"),
        ):
            assert str(s[k]) == item[col], (seed, item["day"], k)
    assert w["day"] == 720
    path = START / f"start-{seed}.json"
    path.write_text(json.dumps(w, ensure_ascii=False), "utf8")
    return path.name


def main():
    START.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=2) as pool:
        for name in pool.map(rebuild, TOWNS):
            print(name, flush=True)


if __name__ == "__main__":
    main()
