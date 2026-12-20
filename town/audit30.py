"""Check observed actions against outcomes. Inspect an existing journal read-only."""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing

from . import confirm33, industry, launch21, server

RATE_DAYS = 7
MODEL_LIMIT = 3
DAILY_LIMIT = 5


def check_frequency(db, arm, day, counts):
    """Escalate clusters before committing a day, counting each affected window once."""
    if not counts.get("技术未执行窗口"):
        return
    if counts["技术未执行窗口"] >= DAILY_LIMIT:
        raise ValueError("当日多次技术未执行，保留日初存档待核对")
    recent = Counter(counts)
    for (model,) in db.execute(
        "SELECT model FROM frames WHERE id=? AND day>? AND day<?",
        (arm, day - RATE_DAYS, day),
    ):
        recent.update(server.unpack(model).get("decisionAudit", {}))
    for key, value in recent.items():
        if key.startswith("技术未执行窗口/") and value >= MODEL_LIMIT:
            raise ValueError(f"近{RATE_DAYS}日同一模型多次技术未执行 {key} {value}")


def check_day(world, log, last=None):
    findings = Counter()
    counts = Counter()
    day = world["day"]
    fresh = world["cfg"].get("social30")
    simple = world["cfg"].get("simple38")
    rows = {}
    meetings = set()
    arranged = set()
    deliveries = Counter()
    for event in world["evidence"]:
        actor = event.get("actor")
        if event["kind"] == "choice":
            key = f"{world['seed']}/{day}/{actor}/{event['slot']}"
            if key in rows:
                findings["重复决策"] += 1
            rows[key] = event
        elif event["kind"] == "meeting":
            meetings.update((actor, event["peer"]))
            counts["共同活动/" + world["people"][actor]["activity"]] += 1
        elif event["kind"] == "invite39" and event["event"] == "met":
            arranged.update((actor, event["peer"]))
        elif event["kind"] in ("message", "returned"):
            deliveries[actor] += 1
            counts["送达" if event["kind"] == "message" else "退回"] += 1
    if rows.keys() != log.keys():
        findings["决策与事件键不同"] += 1
    if simple:
        from . import decision31

        # Replay the chosen recipients, including their identities and living status.
        # Counting envelopes alone cannot distinguish a missing peer from a duplicate.
        try:
            decision31.verify_day(world, log)
        except ValueError as exc:
            findings[str(exc)] += 1
    for p in world["people"]:
        if not p["alive"] or p["born"] == day:
            continue
        if sum(p["minutes"].values()) != 1440 or p["cash"] != p["start"] + sum(
            x for _, x in p["balance"]
        ):
            findings["时间或余额不符"] += 1
        if p["paid"] != sum(
            x for label, x in p["balance"] if label == "劳动工资" and x > 0
        ):
            findings["工资不符"] += 1
        if p.get("coop") is not None and p.get("pool") != "合作":
            findings["未经同意合作"] += 1
        if p.get("tomorrow_night") and p.get("nightRequest") != "夜班":
            findings["未申请夜班"] += 1
        if not p["meals"]:
            counts["零餐人日"] += 1
            if f"{world['seed']}/{day}/{p['id']}/market" not in rows:
                counts["零餐且无晚市窗口"] += 1

    for key, e in rows.items():
        if key not in log:
            continue
        slot, i, pick, extras = e["slot"], e["actor"], e["pick"], e["extras"]
        r = log[key]
        p = world["people"][i]
        obs = json.loads(r["messages"][1]["content"])
        receipt = r.get("receipt")
        counts[slot] += 1
        missed = confirm33.missed_fields(r)
        if missed:
            counts["技术未执行窗口"] += 1
            counts["技术未执行窗口/" + r["route"]] += 1
            counts.update("技术未执行/" + field for field in missed)
        if (missed or None) != e.get("技术未执行") or (missed or None) != (
            receipt or {}
        ).get("技术未执行"):
            findings["技术未执行与回执不符"] += 1
        if not receipt or receipt != p.get("lastSettlement", {}).get(slot):
            findings["回执缺失或未存入记忆"] += 1
            continue
        if last is not None:
            if last.get((i, slot)) != obs.get("上次同类选择与结算"):
                findings["上次回执未展示"] += 1
            last[i, slot] = receipt
        if (
            r["status"] != "valid"
            or r["result"][0] != pick
            or pick not in r["mapping"].values()
        ):
            findings["决策映射异常"] += 1
        if slot == "market":
            request = 0 if pick == "pass" else int(pick)
            if (
                request != receipt["申请份数"]
                or receipt["购入"] + receipt["自用库存"] + receipt["救济"] != p["food"]
                or receipt["购入"] * world["market"]["price"] != receipt["食材支出"]
            ):
                findings["食材结算异常"] += 1
            if not p["meals"] and not request and "1" in e["menu"] and obs["开市供给"]:
                counts["零餐且有选项有供给但未订餐"] += 1
                if world["market"]["waste"]:
                    counts["其中当天仍有食材报损"] += 1
            for quantity in obs["服务余量"].values():
                if not quantity:
                    counts["无外部供货的服务选项"] += 1
                    if fresh:
                        findings["仅本人供货却可加购"] += 1
            if "extra" in extras:
                from . import policy42

                cost = policy42.service_price(world, p, extras["extra"])
                if receipt["服务支出"] != (
                    cost if receipt["加购结果"] == "成交" else 0
                ):
                    findings["服务扣款异常"] += 1
            if "aid" in extras:
                counts["申请援助他人"] += 1
                if p.get("aidReceipt", {}).get("日") != day:
                    counts["申请援助他人未成交"] += 1
        elif slot == "work":
            minutes = p["minutes"].get("工作", 0)
            if pick == "pass" and minutes:
                findings["放弃后仍工作"] += 1
            if pick.startswith("job"):
                if not minutes:
                    counts["明确自营未开工"] += 1
                    if fresh:
                        findings["自营被拦截"] += 1
                elif int(pick[3:]) != p["work"]:
                    findings["开工职业不符"] += 1
            if (
                pick in ("seek", "crew")
                and not p["staff"]
                and p["worker"] is None
                and minutes
            ):
                counts["求职或招工未成转自营"] += 1
        elif slot == "social":
            if (i in meetings) != (p["meet"] is not None) or (
                pick == "pass" and i in meetings and i not in arranged
            ):
                findings["见面与同意记录不符"] += 1
            if r["result"][1]:
                counts["有表达标签" if simple else "有正文"] += 1
                if not deliveries[i]:
                    counts[
                        "有标签无投递或退信" if simple else "有正文无投递或退信"
                    ] += 1
            if simple and pick == "mail" and not e.get("withdrawn"):
                if deliveries[i] > 1:
                    counts["多人表达窗口"] += 1
            elif fresh and deliveries[i] != int(bool(e.get("通信"))):
                findings["通信状态与事件不符"] += 1
            if (
                fresh
                and r["result"][1]
                and not e.get("withdrawn")
                and not deliveries[i]
            ):
                findings["信件无下文"] += 1
    if world["cfg"].get("daily40"):
        from . import daily40

        daily40.audit(world, rows, log, counts, findings)
    if world["cfg"].get("balance42"):
        from . import policy42

        policy42.check_day(world, rows, log, counts, findings)
    if world["cfg"].get("balance43"):
        from . import policy43

        policy43.check_day(world, rows, log, counts, findings)
    return counts, findings


def inspect(db):
    counts, findings = Counter(), Counter()
    for (arm,) in db.execute("SELECT DISTINCT id FROM frames"):
        last = {}
        for frame, log in db.execute(
            "SELECT model,log FROM frames JOIN decisions USING(id,day) WHERE id=? AND day>0 ORDER BY day",
            (arm,),
        ):
            daily, errors = check_day(server.unpack(frame), server.unpack(log), last)
            counts.update(daily)
            findings.update(errors)
    return counts, findings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "stage",
        choices=(
            "formal29",
            "formal30",
            "formal30b",
            "formal30c",
            "formal31",
            "formal32",
            "formal33",
            "formal34",
            "probe40",
            "probe40b",
            "probe39",
            "probe39b",
            "probe38",
            "probe38b",
        ),
    )
    stage = parser.parse_args().stage
    path = launch21.ROOT / "runs" / stage / "study.sqlite"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        counts, errors = inspect(db)
    print(json.dumps({"观察": counts, "不一致": errors}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
