"""Closed first-three-day samples with the same seed and model assignment."""
import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing

import menu_rank41
from town import (
    admit21, choice31, decision31, engine, launch21, launch29, launch40,
    launch44, menu41, policy, server,
)

NAMES = menu_rank41.MODELS


def analyze(folder, days):
    path = folder / "study.sqlite"
    spec = launch29.read(folder / "manifest.json")
    routes = spec["assignments"]["210801"]
    if routes != launch29.read(launch40.REGISTRATION)["assignments"]["210801"]:
        raise ValueError("模型分组不同")
    stats = defaultdict(Counter)
    milestones = []
    errors = Counter()
    missed_meal_days = defaultdict(Counter)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        def add(model, metric, n=1):
            stats[NAMES[model]][metric] += n
            stats["all"][metric] += n

        for day, frame, log, surveys in db.execute(
            "SELECT day,model,log,surveys FROM frames JOIN decisions USING(id,day) "
            "WHERE id=1 AND day<=? ORDER BY day", (days,)
        ):
            world = server.unpack(frame)
            assert world["seed"] == 210801
            for actor, items in server.unpack(surveys).items():
                for record in items:
                    add(routes[int(actor)], "survey_" + record["status"])
            if not day:
                continue
            snapshot = engine.stats(world)
            records = server.unpack(log)
            for p in world["people"][:len(routes)]:
                if not p["alive"] or p["meals"] or p["born"] == day:
                    continue
                owner = routes[p["id"]]
                add(owner, "zero_meals")
                missed_meal_days[owner][p["id"]] += 1
                row = records.get(f"210801/{day}/{p['id']}/market")
                if row is None:
                    add(owner, "zero_absent")
                    continue
                add(owner, "zero_choice_" + row["result"][0])
                add(owner, "zero_offered_food", int("1" in row["mapping"].values()))
                obs = json.loads(row["messages"][1]["content"])
                add(owner, "zero_cash_enough", int(obs["现金"] >= world["market"]["price"]))
                free_stock = any(
                    item["行动"].startswith("取一份自己库存")
                    and item["预览"]["应付"] == 0 for item in obs["选项"]
                )
                add(owner, "zero_free_own_stock", int(free_stock))
            milestones.append({
                "day": day, "population": snapshot["population"],
                "supply": world["market"]["supply"], "demand": world["market"]["demand"],
                "sold": world["market"]["sold"], "own_use": world["market"]["ownUse"],
                "gini": snapshot["gini"], "happiness": snapshot["happy"],
                "zero_meals": sum(p["meals"] == 0 for p in world["people"] if p["alive"] and p["born"] < day),
                "worked": sum(p["minutes"].get("工作", 0) > 0 for p in world["people"] if p["alive"]),
            })
            for person in world["people"][:len(routes)]:
                if person["alive"]:
                    add(routes[person["id"]], "worked", int(person["minutes"].get("工作", 0) > 0))
            for key, row in records.items():
                _, _, actor, slot = key.split("/")
                model = row["route"]
                assert routes[int(actor)] == model
                counts = Counter()
                launch21.count_decision(counts, row)
                add(model, "windows")
                add(model, "fallback", counts["回退"])
                add(model, "technical", counts["技术未执行窗口"])
                add(model, "retry_windows", int(counts["重试"] > 0))
                add(model, slot + "_windows")
                add(model, slot + "_retries", counts["重试"])
                add(model, slot + "_passes", counts["主动放弃"])
                if slot in ("work", "market"):
                    add(model, slot + "_primary_first", int(row["answerNumber"] == 1))
                    draft = row.get("confirmation33", {}).get("draft", row["attempts"][-1]["raw"])
                    main_code = str(json.loads(draft)["pick"])
                    shown = json.loads(row["messages"][1]["content"])["选项"]
                    codes = [x["编号"] for x in shown]
                    add(model, slot + "_lowest_code", int(main_code == min(codes)))
                    if slot == "market":
                        skip_first = row["mapping"][codes[0]] in ("0", "pass")
                        not_ordered = row["mapping"][main_code] in ("0", "pass")
                        order = "no_food_first" if skip_first else "food_first"
                        add(model, order + "_offered")
                        add(model, order + "_no_order", int(not_ordered))
                        meal = json.loads(row["messages"][1]["content"])["今晚用餐"]
                        if not meal["今天已吃"] and not meal["家中可吃餐数"]:
                            add(model, "empty_no_meals_yet")
                            add(model, "empty_no_order", int(not_ordered))
                            add(model, "empty_" + order + "_offered")
                            add(model, "empty_" + order + "_no_order", int(not_ordered))
                        add(model, "market_first_position", int(main_code == codes[0]))
                        add(model, "market_expected_first", 1 / len(codes))
                        add(model, "market_last_position", int(main_code == codes[-1]))
                        if row["receipt"]["全日实吃餐数"] == 0:
                            add(model, "market_zero_first_position", int(main_code == codes[0]))
                    mapped = row["result"][0]
                    if slot == "work":
                        add(model, "work_" + ("job" if mapped.startswith("job") else mapped))
                    else:
                        add(model, "market_" + mapped)
                    if row.get("menu41"):
                        raw = json.loads(row["menu41"]["wire"][-1]["raw"])
                        add(model, slot + "_valid_pick_code", int(str(raw.get("pick")) in row["mapping"]))
                        add(model, "leisure_by_code", int(str(raw.get("leisure")) in row["menu41"]["codes"]))
                    plan = row["receipt"].get("个人休闲")
                    if plan:
                        add(model, "leisure_offered")
                        add(model, "leisure_" + plan["指定"])
                    continue
                add(model, "social_" + choice31.family(row["result"][0]))
                for step in row.get("phases31", []):
                    phase = step["phase"]
                    if phase.startswith("reply"):
                        phase = "reply"
                    if step["attempt"] == 1:
                        add(model, phase + "_questions")
                        add(model, phase + "_first", int("error" not in step))
                    if phase == "target" and "error" not in step:
                        answer = json.loads(step["raw"])
                        if "outing" in answer and answer["outing"] is None:
                            add(model, "optional_null_outing")
                        if "mood" in answer and answer["mood"] is None:
                            add(model, "optional_null_mood")
                    if "error" in step:
                        errors[(phase, step["error"])] += 1
                if spec["stage"] == launch44.TRIAL.name:
                    _, prompts = decision31.replay(row)
                    actions = [(s, p) for s, p in zip(row["phases31"], prompts[:len(row["phases31"])], strict=True)
                               if s["phase"] == "action" and "error" not in s]
                    if actions:
                        step, prompt = actions[-1]
                        options = re.findall(r"(?m)^(\d{2}) 【([^】]+)】", prompt[1]["content"])
                        chosen = str(json.loads(step["raw"])["action"])
                        rank = next((j for j, item in enumerate(options, 1) if chosen in item), None)
                        if rank:
                            add(model, "action_ranked")
                            add(model, "action_first_position", int(rank == 1))
                            add(model, "action_expected_first", 1 / len(options))
                            add(model, "action_lowest_code", int(chosen == min(c for c, _ in options)))
        assert len(milestones) == days
        for day in range(0, days+1):
            for key, model, fee, data in db.execute(
                "SELECT k,model,fee,reply FROM calls WHERE k GLOB ?", (f"210801/{day}/*",)
            ):
                call = server.unpack(data)
                slot = key.split("/")[3]
                add(model, "costCNY", fee)
                add(model, slot + "_calls")
                add(model, "requests")
                add(model, "network_errors", int(bool(call.get("error"))))
                add(model, "truncated", int(call.get("finish") == "length"))
                add(model, "network_retries", int("/net/" in key))
                if not day:
                    continue
                add(model, "decision_truncated", int(call.get("finish") == "length"))
                add(model, "decision_cost", fee)
                add(model, "decision_input", call.get("input") or 0)
                add(model, "decision_output", call.get("output") or 0)
                add(model, slot + "_output", call.get("output") or 0)
                add(model, slot + "_input", call.get("input") or 0)

    for model, people in missed_meal_days.items():
        add(model, "zero_unique_people", len(people))
        add(model, "zero_multiple_days", sum(n > 1 for n in people.values()))
    _, positions, _ = menu_rank41.measure(path, 1, days)
    for model, group in positions.items():
        for name, label in (("工作全菜单", "work"), ("仅具体职业", "job"), ("仅具体活动", "leisure")):
            cell = group[name]
            add(model, label + "_ranked", cell.n)
            add(model, label + "_first_position", cell.first)
            add(model, label + "_expected_first", cell.expected_first)
            add(model, label + "_top3", cell.top_three)
            add(model, label + "_expected_top3", cell.expected_three)
    return {
        "stage": folder.name, "daily": milestones,
        "models": dict(stats), "errors": [[phase, reason, n] for (phase, reason), n in errors.most_common()],
    }


def work_retries(folder, days):
    counts = defaultdict(Counter)
    with closing(sqlite3.connect((folder / "study.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        for day, blob in db.execute("SELECT day,log FROM decisions WHERE id=1 AND day BETWEEN 1 AND ?",(days,)):
            for key, row in server.unpack(blob).items():
                if not key.endswith("/work"):
                    continue
                model = NAMES[row["route"]]
                c = counts[model]
                c["工作窗口"] += 1
                choices = row["menu41"]
                wire = choices["wire"]
                c["一次通过"] += len(wire) == 1
                c["第二次通过"] += len(wire) == 2
                c["第三次通过"] += len(wire) == 3
                c["重答次数"] += len(wire) - 1
                if len(wire) <= 1:
                    continue
                try:
                    answer = choice31.parse(wire[0]["raw"])
                except ValueError:
                    c["首答无效JSON"] += 1
                    continue
                value = str(answer.get("pick"))
                books = {**choices["fields44"], "leisure": choices["codes"]}
                if value not in row["mapping"]:
                    c["首答主编号不在菜单"] += 1
                    kind = next((k for k,book in books.items() if value in book), "其他")
                    c["首答主编号属于/" + kind] += 1
                if str(answer.get("leisure")) not in books["leisure"] and "leisure" in answer:
                    c["首答休闲编号不在菜单"] += 1
                actions = json.loads(row["messages"][1]["content"])["选项"]
                accepted = str(choice31.parse(wire[-1]["raw"])["pick"])
                c["重答后选择首项"] += accepted == actions[0]["编号"]
    return counts


def ledger_by_day(folder):
    with closing(sqlite3.connect((folder / "study.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        days = []
        for day, calls, completed, cost in db.execute(
            "SELECT CAST(substr(k,8,instr(substr(k,8),'/')-1) AS INTEGER),"
            "count(*),count(reply),sum(fee) FROM calls GROUP BY 1 ORDER BY 1"
        ):
            if completed != calls:
                raise ValueError("仍有在途请求")
            days.append({"day": day, "calls": calls, "estimatedCNY": round(cost, 10)})
        return days


def first_format_problems(folder):
    results = Counter()
    seen = set()
    with closing(sqlite3.connect((folder / "study.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        for key, blob in db.execute("SELECT k,reply FROM calls WHERE k LIKE '%/work/%' ORDER BY rowid"):
            reply = server.unpack(blob)
            results["truncated"] += int(reply.get("finish") == "length")
            results["networkErrors"] += int(bool(reply.get("error")))
            actor = key.split("/")[2]
            if actor in seen or reply.get("error"):
                continue
            seen.add(actor)
            results["firstReplies"] += 1
            try:
                answer = choice31.parse(reply["raw"])
            except ValueError:
                results["invalidJSON"] += 1
                continue
            if isinstance(answer.get("pick"), list):
                results["multiplePick"] += 1
                if (len(answer["pick"]) == 3 and isinstance(answer.get("leisure"), list)
                        and len(answer["leisure"]) == 2):
                    results["threeAndTwo"] += 1
    return results


def report():
    live = launch44.TRIAL
    candidate = launch44.candidate(admit21.plan21())
    trial = launch44.trial_spec(candidate)
    proof = launch29.read(live / "verified.json")
    if launch29.read(live / "manifest.json") != trial or not proof["ok"]:
        raise ValueError("短试未通过")
    if proof["database"] != launch40.database_hash(live) or proof["manifest"] != policy.fingerprint(trial):
        raise ValueError("短试核验版本或数据库不一致")
    with menu41.menu_rules():
        current = analyze(live, 3)
        historical = analyze(launch40.FOLDER, 3)
        partial = analyze(launch44.ROOT / "runs/probe44b", 2)
    if (current["models"]["all"]["requests"] != proof["calls"]
            or round(current["models"]["all"]["costCNY"], 10) != proof["cost"]):
        raise ValueError("费用或请求统计不一致")
    by_day = {
        name: ledger_by_day(launch44.ROOT / "runs" / name)
        for name in (*launch44.STOPPED_TRIALS, live.name)
    }
    expense = round(sum(item["estimatedCNY"] for days in by_day.values() for item in days), 10)
    remaining = round(launch40.budget(candidate) - proof["cost"], 10)
    if not 0 < expense <= launch44.TRIAL_CAP:
        raise ValueError("试验费用超出授权")
    return {
        "mode": "live", "trialLimit": launch44.TRIAL_CAP,
        "trialExpenseCNY": expense, "remainingProjectCNY": remaining,
        "billingByDayIncludingUnsettled": by_day,
        "workRetryDetails": {
            "probe44b": work_retries(launch44.ROOT / "runs/probe44b", 2),
            live.name: work_retries(live, 3),
        },
        "firstTrial": first_format_problems(launch44.ROOT / "runs/probe44"),
        "secondTrialSettledOnly": partial,
        "historicalSameSeed": historical, "completeTrial": current,
        "proof": {k: proof[k] for k in ("ok", "database", "manifest", "calls", "cost", "metrics", "daily40", "choicesByModel")},
        "invitations": proof["invitations"]["total"],
        "traffic": proof["traffic"]["total"],
    }


if __name__ == "__main__":
    result = report()
    output = launch44.ROOT / "output" / "probe44"
    output.mkdir(exist_ok=True, parents=True)
    (output / "五模型短试数据.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print(result["trialExpenseCNY"], result["remainingProjectCNY"], result["proof"]["ok"])
