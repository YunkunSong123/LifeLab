"""Read-only observer. Deliberately does not assign consciousness scores."""

import argparse
import json
from contextlib import closing
from statistics import mean

from .server import DATABASE, ROOT, Archive


def portrait(p):
    answers = [v for _, v in p.get("profiles", [])]
    if not answers:
        return {}
    means = [round(mean(column), 2) for column in zip(*answers, strict=True)]
    axes = ["IE", "SN", "TF", "JP"]
    label = "".join(
        "?" if abs(value - 3) < 0.5 else pair[int(value > 3)]
        for pair, value in zip(axes, means[5:], strict=True)
    )
    return dict(n=len(answers), dimensions=means[:5], axes=means[5:], exploratory=label)


def evidence(w):
    """Conditional on choosing a meeting. Match on prior contact and action eligibility."""
    roles = {"雇主", "受雇", "自营"}
    for row in w.get("evidence", []):
        base = dict(day=w["day"], source=w.get("mode", "")) | row
        if row["kind"] != "choice":
            yield base
            continue
        if row.get("withdrawn") or row.get("source") == "fallback":
            continue
        if row["slot"] != "social":
            continue
        pick = row["pick"]
        if not pick.startswith(("meet", "friend", "give", "refer")):
            continue
        candidates = row["peers"]
        action = pick.rstrip("0123456789")
        own = row["prior"]
        peer, role, n, friend, trade = candidates[int(pick[len(action) :])]
        if own not in roles or role not in roles:
            continue
        matched = [
            r
            for j, (_, r, count, f, tr) in enumerate(candidates)
            if r in roles
            and (count, f, tr) == (n, friend, trade)
            and action + str(j) in row["menu"]
        ]
        same = sum(r == own for r in matched)
        if 0 < same < len(matched):
            yield dict(
                kind="matched",
                day=w["day"],
                actor=row["actor"],
                peer=peer,
                action=action,
                position=own,
                other=role,
                selected=int(own == role),
                available=same / len(matched),
                source=row["source"],
            )


def metrics(w):
    alive = [p for p in w["people"] if p["alive"] and p["age"] >= 18]
    data = [
        p["reports"][-1][1]
        for p in alive
        if p.get("reports") and p["reports"][-1][0] == w["day"]
    ]
    progress = [p["goalProgress"] for p in alive if p.get("goalProgress") is not None]
    res = dict(
        reports=len(data),
        reported=round(mean(data), 2) if data else None,
        goalCount=len(progress),
        goalMean=round(mean(progress), 2) if progress else None,
        clubs=len(w.get("clubs", {})),
        joint=0,
        reflections=0,
        matched=0,
        noCash=0,
        missedMarket=0,
        unfilledFood=0,
        otherZero=0,
    )
    for row in evidence(w):
        if row["kind"] in ("collective", "reflection", "matched"):
            key = {
                "collective": "joint",
                "reflection": "reflections",
                "matched": "matched",
            }[row["kind"]]
            res[key] += 1
    if w.get("minute", 1440) == 1440:
        for p in w["people"]:
            if not p["alive"] or p["born"] >= w["day"] or p.get("meals"):
                continue
            request = p.get("foodRequest")
            if not request:
                res["missedMarket"] += 1
            elif request[1] < request[2] and not p["food"]:
                res["noCash"] += 1
            elif request[0] and not p["food"]:
                res["unfilledFood"] += 1
            else:
                res["otherZero"] += 1
    return res


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("world", type=int)
    args = parser.parse_args()
    path = ROOT.parent / "runs" / DATABASE
    if not path.is_file():
        parser.error("没有本地存档")
    a = Archive(path)
    out = path.parent / f"observations-{args.world}.jsonl"
    with closing(a.db):
        start = a.db.execute(
            "select origin from worlds where id=?", (args.world,)
        ).fetchone()
        if not start or not a.get(args.world, start[0])["cfg"].get("civic"):
            parser.error("请选择新版本世界")
        with out.open("w", encoding="utf8") as target:
            for day in range(start[0] + 1, a.last(args.world) + 1):
                w = a.get(args.world, day)
                for row in evidence(w):
                    target.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(out)


if __name__ == "__main__":
    main()
