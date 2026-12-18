"""Feed each rule decision through the real transport parser, with zero network I/O."""

import json
from collections import Counter, deque

from . import engine
from .audit13 import OUT
from .community import CommunitySession


def compare(days=84, n=100, seed=73001, meter=None):
    queue = deque()
    counts = Counter()

    def responder(route, messages):
        if meter:
            meter(route, messages)
        row = queue.popleft()
        data = json.loads(messages[1]["content"])
        assert data["分钟"] == row["time"]
        assert set(data["选项"]) == set(row["menu"]) | {"pass"}
        return json.dumps(dict(pick=row["pick"], **row["extras"]), ensure_ascii=False)

    rule = engine.create(n, seed)
    peer = engine.create(n, seed)
    session = CommunitySession(n, seed, responder)
    for day in range(1, days + 1):
        engine.advance(rule)
        queue.extend(row for row in rule["evidence"] if row["kind"] == "choice")
        counts.update(rule["actions"])
        engine.advance(peer, decisions=session)
        assert not queue and session.summary().get("fallback", 0) == 0
        for key in rule:
            if key not in ("mode", "evidence"):
                if rule[key] != peer[key]:
                    raise AssertionError((day, key))
        for a, b in zip(rule["evidence"], peer["evidence"], strict=True):
            assert dict(a, source="same") == dict(b, source="same")
        counts.update(
            row["kind"] for row in peer["evidence"] if row["kind"] != "choice"
        )
        counts.update(
            label
            for a, b, amount, label in rule["ledger"]
            if label
            in ("技能课", "演出", "床垫", "外卖", "朋友互助", "诊疗", "劳动工资")
        )
        # Full multi-day replay is covered separately, do not retain all prompts.
        session.log.clear()
        session.used.clear()
    last = rule["history"][-1]
    return dict(
        days=days,
        initial=n,
        seed=seed,
        counts=dict(counts),
        pairs=last["couples"],
        friends=last["ties"],
        clubs=len(rule["clubs"]),
        externalCalls=0,
    )


if __name__ == "__main__":
    result = compare()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "parity.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), "utf8"
    )
    print(result)
