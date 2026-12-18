"""Score first answers and replay accepted orders with no API access."""

import csv
import json
import sqlite3
from collections import Counter
from contextlib import closing, nullcontext
from copy import deepcopy

from . import (
    behavior30,
    cognition17,
    engine,
    launch28,
    launch30,
    policy,
    server,
    society,
)

OUT = behavior30.ROOT / "output/behavior30"


class Fixed:
    assisted = True
    feedback = True

    def __init__(self, records, replace=None):
        self.log = deepcopy(records)
        self.locks = [nullcontext() for _ in range(100)]
        self.routes = range(100)
        self.replace = replace

    def close_day(self, w):
        pass

    def ask(self, w, p, t, slot, menu, **facts):
        key = f"{w['seed']}/{w['day']}/{p['id']}/{slot}"
        if self.replace and self.replace[0] == (p["id"], slot):
            e = self.replace[1]
            pick = e["pick"]
            assert pick == "pass" or pick in menu
            society.validate_fields(e, facts["附加选项"])
            self.log[key] = {"attempts": [{"raw": policy.encode(e)}], "status": "valid"}
            return pick, e.get("message", "")
        if t > 1200 and self.replace is not None and self.replace[0][1] == "market":
            self.log.pop(key, None)
        if not self.log.get(key):
            self.log[key] = {
                "attempts": [{"raw": '{"pick":"pass"}'}],
                "status": "valid",
            }
            return "pass", ""
        row = self.log[key]
        assert set(row["mapping"].values()) == set(menu) | {"pass"}, key
        return row["result"]


def decode(case, arm, call):
    if call.get("error") or call.get("refusal") or call.get("finish") == "length":
        return None
    social = case["slot"] == "social"
    view = cognition17.Presentation(
        case[arm],
        case["mapping"],
        None if social else 256,
        policy.UNLIMITED if social else None,
    )
    allowed = json.loads(case[arm][1]["content"])["可选顶层字段及合法值"]
    try:
        raw = launch28.normalize(
            view, call["raw"], list(view.mapping.values()), allowed
        )
        return json.loads(view.decode(raw))
    except ValueError:
        return None


def history(db, day):
    frame = db.execute(
        "SELECT model FROM frames WHERE id=1 AND day=?", (day - 1,)
    ).fetchone()
    log = db.execute(
        "SELECT log FROM decisions WHERE id=1 AND day=?", (day,)
    ).fetchone()
    return server.unpack(frame[0]), server.unpack(log[0])


def execute(start, records, case, answer):
    w = deepcopy(start)
    i = case["person"]
    slot = case["slot"]
    if slot != "market":
        w["cfg"].update(launch30.SETTINGS)
        w["projects30"] = {
            f"85-{j}": {
                "team": [4, j],
                "title": "短片放映",
                "status": "邀请",
                "day": 85,
                "until": 88,
            }
            for j in range(30)
            if j != 4
        }
        records = {}
    session = Fixed(records, ((i, slot), answer) if answer else None)
    if slot == "market":
        session.log = {
            k: v
            for k, v in session.log.items()
            if json.loads(v["messages"][1]["content"])["分钟"] <= 1200
        }
    engine.advance(w, decisions=session)
    p = w["people"][i]
    choice = next(
        e
        for e in w["evidence"]
        if e["kind"] == "choice" and e["actor"] == i and e["slot"] == slot
    )
    if answer:
        assert choice["pick"] == answer["pick"]
    if slot == "market":
        return {"portions": p["food"], "ate": int(p["meals"] > 0)}
    if slot == "work":
        return {
            "worked": int(bool(p["minutes"].get("工作"))),
            "targetDone": int(
                p["work"] == int(case["target"][3:]) and bool(p["minutes"].get("工作"))
            ),
        }
    target = case["target"]
    ok = choice["pick"] == target
    if target.startswith("accept:"):
        ok = ok and choice.get("directReceipt", {}).get("结果") == "已合作"
    else:
        ok = (
            ok
            and choice.get("通信") == "已送达"
            and answer.get("to") == case["recipient"]
        )
    return {
        "targetDone": int(ok),
        "delivery": choice.get("通信", ""),
        "text": answer.get("message", ""),
        "to": answer.get("to", ""),
    }


def score(db, spec):
    results = {}
    for key, reply in db.execute(
        "SELECT k,reply FROM calls WHERE reply IS NOT NULL ORDER BY rowid"
    ):
        call = server.unpack(reply)
        if not call.get("error"):
            results[key.split("/net/")[0]] = call
    assert set(results) == {k for k, _ in spec["requests"]}
    rows = []
    with closing(behavior30.source()) as source:
        for n, c in enumerate(spec["cases"]):
            if not any(int(key.split("/")[1]) == n for key in results):
                continue
            start, records = history(source, c["day"])
            if c["slot"] == "market":
                assert execute(start, records, c, None) == {"portions": 0, "ate": 0}
            seen = {}
            for label in behavior30.LABELS:
                for arm in ("A", "B"):
                    key = f"{label}/{n}/{c['slot']}/{arm}"
                    if key not in results:
                        continue
                    call = results[key]
                    answer = decode(c, arm, call)
                    row = {
                        "case": int(c["original"].split("/")[1])
                        if "original" in c
                        else n,
                        "model": label,
                        "slot": c["slot"],
                        "day": c["day"],
                        "person": c["person"],
                        "arm": arm,
                        "stock": c.get("stock", ""),
                        "input": call["input"],
                        "output": call["output"],
                        "target": c.get("target", ""),
                        "pick": answer["pick"] if answer else "INVALID",
                        "valid": int(answer is not None),
                        "first": int(
                            json.loads(call["raw"])["pick"]
                            == json.loads(c[arm][1]["content"])["选项"][0]["编号"]
                        ),
                    }
                    if answer:
                        signature = policy.encode(answer)
                        if signature not in seen:
                            seen[signature] = execute(start, records, c, answer)
                        row.update(seen[signature])
                        if c["slot"] == "market":
                            row["ordered"] = int(answer["pick"] not in ("pass", "0"))
                    rows.append(row)
    return rows


def export(folder, name):
    path = folder / "study.sqlite"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        spec = json.loads(db.execute("SELECT spec FROM meta").fetchone()[0])
        rows = score(db, spec)
        cost = db.execute("SELECT count(*),sum(fee) FROM calls").fetchone()
    OUT.mkdir(exist_ok=True)
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
        fields = list(dict.fromkeys(k for r in rows for k in r))
        writer = csv.DictWriter(f, fields)
        writer.writeheader()
        writer.writerows(rows)
    print(cost)
    for label in behavior30.LABELS:
        for slot in ("market", "work", "social"):
            group = [r for r in rows if r["model"] == label and r["slot"] == slot]
            print(
                label,
                slot,
                Counter(
                    (
                        r["arm"],
                        r.get("ordered", r.get("targetDone", "invalid")),
                        r.get("ate"),
                    )
                    for r in group
                ),
            )


if __name__ == "__main__":
    from . import order30, retest30, retry30

    export(behavior30.FOLDER, "decisions.csv")
    export(retest30.FOLDER, "retest.csv")
    export(retry30.FOLDER, "retry.csv")
    export(order30.FOLDER, "order.csv")
