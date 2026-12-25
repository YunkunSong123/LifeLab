"""Read-only audit and isolated offline sensitivity tests. No API calls."""

import csv
import json
import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import patch

from . import admit21, crisis29, engine, industry, institutions, launch21, server
from .relief29 import weighted

ROOT = launch21.ROOT
OUT = ROOT / "output" / "audit29"
DB = ROOT / "runs/formal28/study.sqlite"


def metrics(w):
    people = [p for p in w["people"] if p["alive"] and p["born"] < w["day"]]
    workers = [p for p in people if p["minutes"].get("工作")]

    def owner(p):
        return w["people"][p["worker"]] if p["worker"] is not None else p

    farms = [p for p in workers if industry.SECTORS[owner(p)["work"]] == "农业"]
    market = w["market"]
    zero = [p for p in people if not p["meals"]]
    return {
        "日": w["day"],
        "生效事件": "、".join(crisis29.active_events(w)) or "平常",
        "人口": len(people),
        "累计死亡": w["deaths"],
        "实作农业": len(farms),
        "原料限制前": sum(p["beforeInputs"] for p in farms),
        "农业缺料减产": sum(p["rawLost"] for p in farms),
        "产出": w["foodAudit"]["made"],
        "供给": market["supply"],
        "需求": market["demand"],
        "单价": market["price"],
        "损耗": market["waste"],
        "零餐": len(zero),
        "零餐且申请未得": sum(
            bool(p.get("foodRequest", [0])[0]) and not p["food"] for p in zero
        ),
        "欠餐至少20": sum(p["mealDeficit"] >= 20 for p in people),
        "服务产出": sum(p["units"] for p in workers if p not in farms),
        "资产基尼": engine.stats(w)["gini"],
    }


def save(name, rows):
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


original_dawn = engine.dawn
original_inputs = institutions.inputs


def cooldown(w):
    previous = w.get("regimes", {}).get("resources")
    if previous:
        w["lastResourceEnd"] = previous["end"]
    original_dawn(w)
    period = w["regimes"].get("resources")
    if (
        period
        and period["start"] == w["day"]
        and w["day"] - w.get("lastResourceEnd", -99) <= 30
    ):
        del w["regimes"]["resources"]
        w["shock"] = None


def batch(w, p, owner, units, size=4):
    if not w.get("rationed") or industry.SECTORS[owner["work"]] != "农业":
        return original_inputs(w, p, owner, units)
    actual = min(units, owner["raw"] * size)
    owner["raw"] -= (actual + size - 1) // size
    p["rawLost"] += units - actual
    w["rawLost"] += units - actual
    return actual


def paired_inputs(w, p, owner, units):
    return batch(w, p, owner, units, 2)


def branch(start, method, rest):
    w = server.unpack(start)
    rows = []
    with (
        patch.object(engine, "dawn", cooldown if rest else original_dawn),
        patch.object(
            institutions,
            "inputs",
            {"按批": batch, "两份一单位": paired_inputs}.get(method, original_inputs),
        ),
        patch.object(
            institutions,
            "allocate",
            weighted if method == "价格权重" else institutions.allocate,
        ),
    ):
        while w["day"] < 88:
            engine.advance(w)
            rows.append(metrics(w))
            w["history"].clear()
    return {
        "原料方案": method,
        "冷却天数": 30 if rest else 0,
        "新增死亡": w["deaths"] - server.unpack(start)["deaths"],
        "零餐人日": sum(r["零餐"] for r in rows),
        "食材产出": sum(r["产出"] for r in rows),
        "食材损耗": sum(r["损耗"] for r in rows),
        "服务产出": sum(r["服务产出"] for r in rows),
        "期末欠餐至少20": rows[-1]["欠餐至少20"],
    }


def rehearsal(start, candidate=False):
    # Check delivered prompts, not just the bulletin helper.
    w = server.unpack(start)
    if candidate:
        w["cfg"].update(crisis29.SETTINGS)
    plan = admit21.plan21()
    routes = {r["model"]: r for r in plan["models"]}

    def send(key, model, messages):
        return launch21.simulated(routes[model], {"messages": messages})["raw"]

    with ThreadPoolExecutor(8) as pool:
        session = crisis29.Session(w, plan, pool, send)
        engine.advance(w, decisions=session)
    for r in session.log.values():
        obs = json.loads(r["messages"][1]["content"])
        assert (
            obs["当前事件"] == "、".join(crisis29.active_events(w))
            if crisis29.active_events(w)
            else obs["当前事件"] == "平常"
        )
        assert obs.get("生效中规则", {}) == crisis29.bulletin(w)
        if candidate and "生存" in obs:
            assert "病休救治" in obs["生存"]
    return len(session.log)


def main():
    OUT.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
        frames = dict(db.execute("select day,model from frames where id=1 and day<=88"))
        print(
            "decisions",
            sum(
                len(server.unpack(b))
                for (b,) in db.execute(
                    "select log from decisions where id=1 and day<=88"
                )
            ),
        )
    rows = [metrics(server.unpack(frames[d])) for d in range(1, 89)]
    save("daily.csv", rows)
    people = server.unpack(frames[88])["people"]
    deaths = [
        {
            "编号": p["id"],
            "死亡日": p["deathDay"],
            "死因": p["deathCause"],
            "欠餐": p["mealDeficit"],
            "连续零餐": p["fastDays"],
        }
        for p in people
        if not p["alive"]
    ]
    save("deaths.csv", deaths)
    print("deaths", Counter(p["连续零餐"] for p in deaths), rows[-1])
    for a, b in [(1, 52), (53, 66), (67, 70), (71, 84), (85, 88)]:
        print(
            a,
            b,
            [
                sum(r[k] for r in rows[a - 1 : b])
                for k in (
                    "人口",
                    "零餐",
                    "零餐且申请未得",
                    "原料限制前",
                    "农业缺料减产",
                    "产出",
                    "供给",
                    "需求",
                    "损耗",
                )
            ],
            rows[b - 1]["累计死亡"],
        )
    print(
        "prompts",
        [
            (d, rehearsal(frames[d - 1]))
            for d in (53, 54, 62, 63, 66, 67, 71, 84, 85, 86)
        ],
    )
    results = [
        branch(frames[52], method, rest)
        for method in ("按份", "价格权重", "两份一单位", "按批")
        for rest in (False, True)
    ]
    save("branches.csv", results)
    for result in results:
        print(result)


if __name__ == "__main__":
    main()
