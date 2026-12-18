"""Thirty-five offline days, including a memory boundary and a save/load."""

import json
from collections import Counter

from . import engine
from .community import CommunitySession
from .pilot import Fixture
from .policy import MODELS, encode, fingerprint
from .schedule_trial import CONDITIONS, OUT


class CommunityFixture(Fixture):
    """A single seeded responder on every route, only for integration testing."""

    def __call__(self, route, messages):
        data = json.loads(messages[1]["content"])
        menu = data["选项"]
        if not any(k.startswith("meet") for k in menu):
            return super().__call__(route, messages)
        self.count += 1
        if self.rng.random() < 0.20:
            return encode({"pick": "pass"})
        # Exercise the explicit nomination path without consulting ranks or labels.
        nominations = [k for k in menu if k.startswith("friend")]
        options = [k for k in menu if k.startswith("meet")]
        pick = self.rng.choice(nominations or options)
        return encode({"pick": pick, "message": "一起散步吧。"})


def simulate(session, seed, restore):
    w = engine.legacy(100, seed, CONDITIONS["combined"])
    hashes = []
    for day in range(1, 36):
        engine.advance(w, decisions=session)
        hashes.append(fingerprint(w))
        if restore and day in (13, 28):
            w = json.loads(encode(w))
    for p in w["people"][:100]:
        assert len(p["periods"]) == 1 and p["periods"][0]["to"] == 28
    return hashes


def run(out=OUT, seed=73001):
    out.mkdir(exist_ok=True, parents=True)
    fixture = CommunityFixture()
    original = CommunitySession(100, seed, transport=fixture)
    hashes = simulate(original, seed, False)
    path = out / "fixture.jsonl"
    original.write(path)
    replay = CommunitySession(100, seed, replay=path)
    if (
        simulate(replay, seed, True) != hashes
        or replay.used != set(original.log)
        or replay.metrics != original.metrics
    ):
        raise ValueError("replay mismatch")
    frequencies = Counter(key.rsplit("/", 1)[0] for key in original.log)
    assert max(frequencies.values()) <= 3
    assert all(original.routes.count(m) == 20 for m in MODELS)
    recalls = 0
    for key, row in original.log.items():
        memory = json.loads(row["messages"][1]["content"]).get("个人分期合计")
        if memory:
            assert int(key.split("/")[1]) >= 29
            recalls += 1
    assert recalls
    report = dict(
        seed=seed,
        days=35,
        initial=100,
        requests=len(original.log),
        attempts=fixture.count,
        routes=Counter(r["route"] for r in original.log.values()),
        windows=Counter(k.split("/")[-1] for k in original.log),
        social=original.metrics,
        recalls=recalls,
        status=original.summary(),
        replayed=len(replay.used),
        hashes=hashes,
        externalCalls=0,
    )
    (out / "pilot.json").write_text(json.dumps(report, indent=2), "utf8")
    return report


if __name__ == "__main__":
    print({k: v for k, v in run().items() if k != "hashes"})
