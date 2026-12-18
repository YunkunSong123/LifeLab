"""Paired, read-only first-attempt check of joint prompt/schema menu ordering."""

import argparse
import json
from collections import Counter

from .local14 import OUT, SEED, Local
from .policy import validate


def repeat():
    out = OUT / "repeat.json"
    if out.exists():
        raise SystemExit("保留已完成的同序复测")
    rows = [
        json.loads(line)
        for line in (OUT / "conditional.jsonl").read_text("utf8").splitlines()
    ]
    source = {e["key"]: e for e in rows}
    run = json.loads((OUT / "order.json").read_text("utf8"))
    local = Local()
    assert local.digest == run["digest"]
    checks = []
    for pair in run["pairs"]:
        record = source[pair["key"]]
        assert pair["seed"] == SEED + len(local.calls)
        data = json.loads(record["messages"][1]["content"])
        raw = local(record["route"], record["messages"])
        try:
            pick, _ = validate(raw, data["选项"], data["附加选项"])
        except ValueError:
            pick = None
        checks.append(
            dict(
                key=pair["key"],
                raw=raw,
                pick=pick,
                original=pair["original"]["pick"],
                **local.calls[-1],
            )
        )
    valid = [c for c in checks if c["pick"] and c["original"]]
    stats = dict(
        validBoth=len(valid), changed=sum(c["pick"] != c["original"] for c in valid)
    )
    out.write_text(
        json.dumps(
            dict(stats=stats, digest=local.digest, checks=checks),
            indent=2,
            ensure_ascii=False,
        ),
        "utf8",
    )
    print(stats)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", action="store_true")
    if parser.parse_args().repeat:
        return repeat()
    out = OUT / "order.json"
    if out.exists():
        raise SystemExit("保留已完成的顺序测试")
    logs = [
        json.loads(line)
        for line in (OUT / "conditional.jsonl").read_text("utf8").splitlines()
    ]
    original, reverse = Local(), Local()
    assert (
        original.digest
        == reverse.digest
        == json.loads((OUT / "conditional.json").read_text("utf8"))["digest"]
    )
    counts = Counter()
    pairs = []
    for entry in logs:
        _, day, _, slot = entry["key"].split("/")
        if day != "1" or counts[slot] >= 4:
            continue
        counts[slot] += 1
        pair = {"key": entry["key"], "seed": SEED + len(pairs)}
        for label, transport in (("original", original), ("reverse", reverse)):
            system, user = entry["messages"]
            data = json.loads(user["content"])
            menu = data["选项"]
            if label == "reverse":
                menu = data["选项"] = dict(reversed(menu.items()))
            content = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            if label == "original":
                assert content == user["content"]
            raw = transport(entry["route"], [system, {**user, "content": content}])
            try:
                pick, _ = validate(raw, menu, data["附加选项"])
            except ValueError:
                pick = None
            pair[label] = dict(
                raw=raw, pick=pick, first=next(iter(menu)), **transport.calls[-1]
            )
        pairs.append(pair)
    good = [p for p in pairs if p["original"]["pick"] and p["reverse"]["pick"]]
    stats = dict(
        pairs=len(pairs),
        validBoth=len(good),
        changed=sum(p["original"]["pick"] != p["reverse"]["pick"] for p in good),
        first={
            label: sum(p[label]["pick"] == p[label]["first"] for p in good)
            for label in ("original", "reverse")
        },
    )
    out.write_text(
        json.dumps(
            dict(stats=stats, digest=original.digest, pairs=pairs),
            indent=2,
            ensure_ascii=False,
        ),
        "utf8",
    )
    print(stats)


if __name__ == "__main__":
    main()
