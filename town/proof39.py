"""Check invitation authorization, outcomes and receipts independently of execution."""

import argparse
import json
import sqlite3
from contextlib import closing

from . import admit21, contact39, launch29, launch39, proof38, reply39, server


def verify_day(w, log, prior):
    """Rebuild the invitation register using a copy of the previous closed day."""
    day = w["day"]
    entries = {item["id"]: item.copy() for item in prior}
    choices = {}
    answers = {}
    matches = set()
    participants = set()
    for event in w["evidence"]:
        if event["kind"] == "meeting":
            a, b = event["actor"], event["peer"]
            if a == b or participants.intersection((a, b)):
                raise ValueError("同一人一天出现多场见面")
            participants.update((a, b))
            if w["people"][a]["meet"] != b or w["people"][b]["meet"] != a:
                raise ValueError("见面双方与日程不符")
            matches.add((a, b, *event["actions"]))
        if event["kind"] != "choice" or event["slot"] != "social":
            continue
        i = event["actor"]
        row = log[f"{w['seed']}/{day}/{i}/social"]
        obs = json.loads(row["messages"][1]["content"])
        if not obs.get("邀约规则"):
            raise ValueError("没有展示邀约规则")
        for entry in obs["待回应邀约"]:
            a = entry["编号"]
            pending = entries.get(f"{entry['提出日']}-{a}")
            if (
                not pending
                or pending["peer"] != i
                or pending["status"] != "pending"
                or pending["until"] < day
            ):
                raise ValueError("回应名单与前日邀约不符")
        answers[i] = reply39.decisions(row)
        pick = event["pick"]
        action = pick.rstrip("0123456789")
        if action in ("meet", "date", "friend", "home", "child"):
            choices[i] = (action, event["peers"][int(pick[len(action) :])][0])
        elif pick.startswith("withdraw:"):
            choices[i] = ("withdraw", pick.split(":", 1)[1])
    authorized = set()
    for event in w["evidence"]:
        if event["kind"] != "invite39":
            continue
        key = event["id"]
        a, b, act, op = (event[field] for field in ("actor", "peer", "action", "event"))
        p, q = w["people"][a], w["people"][b]
        if a == b or (op != "cancelled" and not (p["alive"] and q["alive"])):
            raise ValueError("不合格的邀约参与者")
        if op in ("sent", "mutual"):
            if key in entries or key != f"{day}-{a}" or choices.get(a) != (act, b):
                raise ValueError("邀约没有发起人的授权")
            if op == "mutual" and choices.get(b) != (act, a):
                raise ValueError("互选缺少另一方授权")
            entries[key] = {
                "id": key,
                "actor": a,
                "peer": b,
                "action": act,
                "day": day,
                "until": day + 2,
                "status": "pending",
            }
        item = entries.get(key)
        if not item or (item["actor"], item["peer"], item["action"]) != (a, b, act):
            raise ValueError("邀约事件没有对应的在途记录")
        if op in ("accepted", "declined", "deferred"):
            expected = {"accepted": "接受", "declined": "婉拒", "deferred": "暂缓"}[op]
            if (
                item["status"] != "pending"
                or not item["day"] < day <= item["until"]
                or answers.get(b, {}).get(a) != expected
            ):
                raise ValueError("邀约回应缺少本人当日授权")
        if op in ("accepted", "mutual"):
            item.update(status="accepted", until=day + 1, accepted=day)
        elif op == "met":
            if (
                act not in ("meet", "date")
                or item["status"] != "accepted"
                or day > item["until"]
                or (a, b, act, act) not in matches
            ):
                raise ValueError("未获双方同意见面或没有实际见面")
            authorized.add((a, b))
            del entries[key]
        elif op == "friends":
            if (
                act != "friend"
                or item["status"] != "accepted"
                or not all(
                    x["links"].get(str(y["id"]), {}).get("count")
                    and x["links"][str(y["id"])]["friend"]
                    for x, y in ((p, q), (q, p))
                )
            ):
                raise ValueError("交友缺少双方同意、见面记录或双向关系")
            del entries[key]
        elif op == "together":
            if (
                act != "home"
                or item["status"] != "accepted"
                or not (
                    p["partner"] == b
                    and q["partner"] == a
                    and p.get("together")
                    and q.get("together")
                )
            ):
                raise ValueError("同住缺少双方同意或伴侣状态不符")
            del entries[key]
        elif op == "expecting":
            if (
                act != "child"
                or item["status"] != "accepted"
                or not (
                    p["partner"] == b
                    and q["partner"] == a
                    and p.get("expect")
                    and p.get("expect") == q.get("expect")
                )
            ):
                raise ValueError("育儿缺少双方同意或预计日期不符")
            del entries[key]
        elif op in ("declined", "expired", "cancelled", "unscheduled"):
            if (
                op == "cancelled"
                and "by" in event
                and any(choices.get(i) != ("withdraw", key) for i in event["by"])
            ):
                raise ValueError("没有撤销授权")
            if op in ("expired", "unscheduled") and (
                day != item["until"]
                or (op == "expired") != (item["status"] == "pending")
            ):
                raise ValueError("邀约提前或延迟失效")
            del entries[key]
        elif op not in ("sent", "deferred"):
            raise ValueError("未知邀约事件")
    for a, b, left, right in matches:
        if left == right and left in ("meet", "date") and (a, b) not in authorized:
            raise ValueError("见面缺少邀约凭据")
    fields = ("id", "actor", "peer", "action", "day", "until", "status", "accepted")

    def canonical(items):
        return sorted(tuple(item.get(key) for key in fields) for item in items)

    if canonical(entries.values()) != canonical(w.get("invites39", [])):
        raise ValueError("日末邀约清单与事件不符")


def verify(folder, spec, *, end=None):
    result = proof38.verify(folder, spec, end=end)
    last = end if end is not None else spec["days"]
    with closing(
        sqlite3.connect((folder / "study.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        db.execute("BEGIN")
        prior = []
        for day, frame, log in db.execute(
            "SELECT day,model,log FROM frames JOIN decisions USING(id,day) "
            "WHERE id=1 AND day<=? ORDER BY day",
            (last,),
        ):
            w = server.unpack(frame)
            if not w["cfg"].get("invite39") or (
                not day
                and (
                    w.get("invites39")
                    or any(
                        p.get("contacts39") or p.get("links") or p.get("notices39")
                        for p in w["people"]
                    )
                )
            ):
                raise ValueError("新世界条件有误或携带历史联系")
            if day:
                verify_day(w, server.unpack(log), prior)
            prior = w.get("invites39", [])
        report = contact39.report(db, end=last)
    if (spec["stage"].startswith("probe") or spec["stage"] == "offline44") and (
        not report["total"]["sent"] or not report["total"]["responded"]
    ):
        raise ValueError("未实际验证邀请和回应")
    result["invitations"] = report
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--retry-trial", action="store_true")
    args = parser.parse_args()
    folder = launch39.RETRY if args.retry_trial else launch39.TRIAL
    spec = launch39.trial_spec(launch39.candidate(admit21.plan21(), folder), folder)
    n, cost = launch39.ledger(folder, spec, {1: launch39.TRIAL_DAYS})
    if (
        not (folder / "summary.json").exists()
        or launch29.read(folder / "manifest.json") != spec
    ):
        raise ValueError("短试尚未结束")
    proof = verify(folder, spec)
    if proof["calls"] != n or proof["cost"] != cost:
        raise ValueError("验证费用与回执不一致")
    proof["database"] = launch39.database_hash(folder)
    (folder / "verified.json").write_text(
        json.dumps(proof, ensure_ascii=False, indent=2), "utf8"
    )
    print(proof["metrics"], proof["invitations"]["total"], proof["cost"])


if __name__ == "__main__":
    main()
