"""Verify the new decisions, ledger and timed activities without contacting providers."""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing

from . import admit21, launch29, launch40, proof39, server


def verify(folder, spec, *, end=None):
    last = spec["days"] if end is None else end
    proof = proof39.verify(folder, spec, end=last)
    totals = Counter()
    activities = Counter()
    people = set()
    by_model = {}
    with closing(
        sqlite3.connect((folder / "study.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        db.execute("BEGIN")
        for day, frame, blob in db.execute(
            "SELECT day,model,log FROM frames JOIN decisions USING(id,day) "
            "WHERE id=1 AND day<=? ORDER BY day",
            (last,),
        ):
            w = server.unpack(frame)
            if not w["cfg"].get("daily40"):
                raise ValueError("缺少新版工作与活动规则")
            if day == 0:
                if any(
                    p.get("leisure40") or p.get("show40") or p.get("displaced")
                    for p in w["people"]
                ):
                    raise ValueError("初始居民携带旧选择")
                continue
            log = server.unpack(blob)
            for key in (
                "演出完整观看",
                "转岗培训人次",
                "结业后首次复工",
                "技术未执行窗口",
            ):
                totals[key] += w["decisionAudit"].get(key, 0)
            for p in w["people"]:
                plan = p.get("leisure40")
                if not p["alive"] or not plan:
                    continue
                row = log[f"{w['seed']}/{day}/{p['id']}/{plan['slot']}"]
                model = by_model.setdefault(row["route"], Counter())
                for group in (model, totals):
                    group["提供选择"] += 1
                    group["指定活动"] += int(bool(plan["choice"]))
                    group["明确不指定"] += int(bool(plan.get("declined")))
                    group["未填写"] += int(
                        not plan["choice"] and not plan.get("declined")
                    )
                    group["实际完成"] += int(bool(plan["minutes"]))
                if plan["minutes"]:
                    activities[plan["choice"]] += 1
                    people.add(p["id"])
    if (spec["stage"].startswith("probe") or spec["stage"] == "offline44") and not totals["实际完成"]:
        raise ValueError("短试未观察到自选休闲落地")
    proof["daily40"] = {
        "total": totals,
        "completedByActivity": activities,
        "participants": len(people),
        "byModel": by_model,
    }
    return proof


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--retry-trial", action="store_true")
    args = parser.parse_args()
    folder = launch40.RETRY if args.retry_trial else launch40.TRIAL
    spec = launch40.trial_spec(launch40.candidate(admit21.plan21(), folder), folder)
    n, cost = launch40.ledger(folder, spec, {1: launch40.TRIAL_DAYS})
    if (
        not (folder / "summary.json").exists()
        or launch29.read(folder / "manifest.json") != spec
    ):
        raise ValueError("短试未完整结束")
    proof = verify(folder, spec)
    if proof["calls"] != n or proof["cost"] != cost:
        raise ValueError("短试费用或请求数不符")
    proof["database"] = launch40.database_hash(folder)
    (folder / "verified.json").write_text(
        json.dumps(proof, ensure_ascii=False, indent=2), "utf8"
    )
    print(proof["metrics"], proof["daily40"], proof["cost"])


if __name__ == "__main__":
    main()
