"""Run seven days on five offline routes, then verify a network-free replay."""

import json
import random
from collections import Counter
from pathlib import Path

from . import engine
from .policy import MODELS, Session, encode, fingerprint

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "audit08"


class Fixture:
    """Fixed, model-blind test answers with reproducible injected failures."""

    def __init__(self):
        self.count = 0
        self.rng = random.Random(709)

    def __call__(self, route, messages):
        self.count += 1
        if self.count in (5, 6, 101):
            raise TimeoutError("offline timeout")
        if self.count in (10, 11):
            return '{"pick":"not-on-menu"}'
        if self.count == 47:
            return "bad-json"
        data = json.loads(messages[1]["content"])
        menu = data["选项"]
        if "meet" in menu:
            if self.rng.random() < 0.75:
                return encode({"pick": "meet", "message": "一起散散步吧。"})
            return encode({"pick": "pass"})
        if "1" in menu:
            return encode({"pick": "1"})
        choices = [k for k in menu if k != "pass"]
        return encode({"pick": self.rng.choice(choices)})


def simulate(session, seed, restart):
    w = engine.legacy(100, seed)
    hashes = []
    for day in range(1, 8):
        engine.advance(w, decisions=session)
        hashes.append(fingerprint(w))
        if restart and day == 3:
            w = json.loads(encode(w))
    return hashes


def run(out=OUT, seed=73001):
    out.mkdir(exist_ok=True, parents=True)
    fixture = Fixture()
    original = Session(100, seed, transport=fixture)
    hashes = simulate(original, seed, False)
    transcript = out / "fixture.jsonl"
    original.write(transcript)
    replay = Session(100, seed, replay=transcript)
    if simulate(replay, seed, True) != hashes or replay.used != set(original.log):
        raise ValueError("state or request mismatch after replay")
    counts = Counter(row["route"] for row in original.log.values())
    windows = Counter(k.split("/")[-1] for k in original.log)
    by_day = Counter(k.rsplit("/", 1)[0] for k in original.log)
    assert max(by_day.values()) <= 3
    assert all(original.routes.count(route) == 20 and counts[route] for route in MODELS)
    assert original.summary()["fallback"] == 2
    report = dict(
        seed=seed,
        days=7,
        initial=100,
        routes=counts,
        windows=windows,
        status=original.summary(),
        requests=len(original.log),
        attempts=fixture.count,
        replayed=len(replay.used),
        hashes=hashes,
        externalCalls=0,
    )
    (out / "pilot.json").write_text(json.dumps(report, indent=2), "utf8")
    return report


if __name__ == "__main__":
    print(run())
