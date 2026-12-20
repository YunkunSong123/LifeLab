"""Read-only inspection of the first 513 settled days of formal34, world one."""

import csv
import gzip
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import ExitStack, closing
from pathlib import Path
from types import SimpleNamespace

from town import (
    confirm33,
    invite39,
    launch40,
    policy,
    probes21,
    proof39,
    replay35,
    reply39,
    routes16,
    server,
    social30,
)

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output/audit42"
LAST = 513
SEED = 210801


def write_line(file, record):
    print(json.dumps(record, ensure_ascii=False, separators=(",", ":")), file=file)


def survey_meter(source, scratch, spec):
    scratch.execute("CREATE TABLE calls(k PRIMARY KEY,model,digest,fee,reply)")
    scratch.executemany(
        "INSERT INTO calls VALUES(?,?,?,?,?)",
        source.execute(
            "SELECT k,model,digest,fee,reply FROM calls WHERE k GLOB '210801/*/probe/*' "
            "AND CAST(substr(k,8,instr(substr(k,8),'/')-1) AS INTEGER) BETWEEN 0 AND ?",
            (LAST,),
        ),
    )
    plan = {
        "exchange_assumption": spec["exchange"],
        "models": [
            dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in spec["models"]
        ],
    }
    bounds = {"cap": launch40.budget(spec), "seed": SEED, "end": LAST}
    return replay35.Receipts(scratch, plan, bounds, LAST)


def invalid_reason(raw):
    if not raw:
        return "空响应或不可用"
    try:
        obj = json.loads(raw)
    except (ValueError, TypeError):
        return "非完整JSON"
    if not isinstance(obj, dict):
        return "非对象"
    return "字段、类型或取值不符"


def surveys(w, routes, meter, saved, out, counts, by_model):
    rebuilt = probes21.collect(w, routes, SimpleNamespace(map=map), meter)
    if rebuilt != saved:
        raise ValueError(f"第 {w['day']} 日问卷与原始回执重放不符")
    for actor, records in saved.items():
        for entry in records:
            kind = entry["kind"]
            key = f"{SEED}/{w['day']}/{actor}/probe/{kind}"
            model, digest, raw = meter.verified[key]
            status = entry["status"]
            group = kind.rstrip("01") if not kind.startswith("配对") else "配对"
            detail = invalid_reason(raw) if status == "无效" else ""
            counts[status] += 1
            if detail:
                counts[detail] += 1
            by_model[model][group][status] += 1
            out.writerow([key, model, kind, status, detail, digest])


def invited(choice):
    action = choice["pick"].rstrip("0123456789")
    if action in invite39.TITLES:
        return choice["peers"][int(choice["pick"][len(action) :])][0]
    return None


def examine_windows(w, log, routes, out, totals, findings):
    actors = set()
    people = w["people"]
    eligible = {p["id"] for p in people if invite39.eligible(p)}
    deliveries = defaultdict(list)
    for e in w["evidence"]:
        if e["kind"] == "message":
            deliveries[e["actor"]].append(e["peer"])
            totals["messages"] += 1
            if e["actor"] not in eligible or e["peer"] not in eligible:
                findings["ineligibleMessage"] += 1
    for index, event in enumerate(w["evidence"]):
        if event["kind"] != "choice" or event["slot"] != "social":
            continue
        actor = event["actor"]
        key = f"{SEED}/{w['day']}/{actor}/social"
        row = log[key]
        obs = json.loads(row["messages"][1]["content"])
        anomalies = []
        if actor in actors or actor not in eligible:
            anomalies.append("duplicateOrIneligible")
        actors.add(actor)
        if (
            row["route"] != routes[actor]
            or row["key"] != key
            or obs["日"] != w["day"]
            or obs["分钟"] != event["time"]
            or row["result"][0] != event["pick"]
            or row["status"] != event["source"]
            or set(row["mapping"].values()) != {"pass", *event["menu"]}
            or row["hash"]
            != policy.fingerprint(
                [row["route"], row["messages"], row["mapping"], row["budget"]]
            )
        ):
            anomalies.append("decisionMismatch")
        fields = obs["可选顶层字段及合法值"]
        for name in social30.RECIPIENT_FIELDS:
            ids = [int(x.rsplit("#", 1)[1]) for x in fields.get(name, [])]
            if len(set(ids)) != len(ids) or set(ids) != eligible - {actor}:
                anomalies.append("recipientRoster")
                break
        targets = [
            int(name.rsplit("#", 1)[1]) for name in social30.recipients(event["extras"])
        ]
        if event["pick"] in social30.DIRECT and targets != deliveries[actor]:
            anomalies.append("directDelivery")
        offered = defaultdict(list)
        for item in event["menu"]:
            action = item.rstrip("0123456789")
            if action in invite39.TITLES:
                target = event["peers"][int(item[len(action) :])][0]
                if target not in eligible or target == actor:
                    anomalies.append("ineligibleTarget")
                offered[action].append(target)
        misses = confirm33.missed_fields(row)
        totals["windows"] += 1
        totals["fallback"] += row["status"] != "valid"
        totals["technicalMiss"] += bool(misses)
        totals["reanswered"] += any(step["attempt"] > 1 for step in row["phases31"])
        totals["pendingRepliesShown"] += len(obs["待回应邀约"])
        totals["mailWindows"] += event["pick"] == "mail"
        totals["mailDelivered"] += (
            len(deliveries[actor]) if event["pick"] == "mail" else 0
        )
        findings.update(anomalies)
        write_line(
            out,
            {
                "key": key,
                "evidence": index,
                "model": row["route"],
                "time": event["time"],
                "digest": row["hash"],
                "pick": event["pick"],
                "target": invited(event),
                "eligible": actor in eligible,
                "offered": offered,
                "replies": reply39.decisions(row),
                "sentTo": deliveries[actor],
                "missed": misses,
                "result": row["receipt"].get("结果"),
                "issues": anomalies,
            },
        )
    if len(actors) != sum(k.endswith("/social") for k in log):
        raise ValueError("社交窗口数与日志不符")


def invitations(w, prior, declined, out, by_action, findings):
    active = {item["id"]: item.copy() for item in prior}
    for index, event in enumerate(w["evidence"]):
        if event["kind"] != "invite39":
            continue
        i, j, action = event["actor"], event["peer"], event["action"]
        directed = i, j, action
        key, op = event["id"], event["event"]
        counts = by_action[action]
        counts[op] += 1
        gap = w["day"] - declined[directed] if directed in declined else None
        conflicts = []
        if op in ("sent", "mutual"):
            for item in active.values():
                if (item["actor"], item["peer"], item["action"]) == directed:
                    conflicts.append(item["id"])
                    counts["duplicate_" + item["status"]] += 1
            if conflicts:
                findings["duplicateActive"] += 1
            if gap is not None and gap <= 7:
                counts["repeat7_" + op] += 1
                counts["sameDay"] += gap == 0
            active[key] = {
                "actor": i,
                "peer": j,
                "action": action,
                "status": "pending",
                "id": key,
            }
        if op == "declined":
            declined[directed] = w["day"]
        if op in ("accepted", "mutual"):
            active[key]["status"] = "accepted"
            declined.pop(directed, None)
            declined.pop((j, i, action), None)
        elif op not in ("sent", "deferred"):
            del active[key]
        write_line(
            out,
            dict(
                day=w["day"],
                evidence=index,
                **event,
                daysAfterDecline=gap,
                activeDuplicates=conflicts,
            ),
        )
    if set(active) != {item["id"] for item in w["invites39"]}:
        raise ValueError("邀约状态不一致")


def relationships(w, stats, out, previous, totals, findings):
    people, day = w["people"], w["day"]
    met = Counter()
    made = set()
    for e in w["evidence"]:
        if e["kind"] == "meeting":
            met[tuple(sorted((e["actor"], e["peer"])))] += 1
        if e["kind"] == "invite39" and e["event"] == "friends":
            made.add(tuple(sorted((e["actor"], e["peer"]))))
    edges = {}
    friends = couples = 0
    for p in people:
        i = p["id"]
        if p["partner"] is not None and people[p["partner"]]["partner"] != i:
            findings["asymmetricPartner"] += 1
        for number, link in p["links"].items():
            j = int(number)
            q = people[j]
            other = q["links"].get(str(i), {})
            if (link["friend"], link["count"]) != (
                other.get("friend", False),
                other.get("count", 0),
            ):
                findings["asymmetricLink"] += 1
            if j <= i:
                continue
            edge = i, j
            pair_live = p["alive"] and q["alive"]
            friend = link["friend"] and pair_live
            partner = p["partner"] == j and pair_live
            if not (link["count"] or friend or partner or edge in met):
                continue
            old_count, old_friend = previous.get(edge, (0, False))
            added = friend and not old_friend
            lost = old_friend and not friend
            issues = []
            if added and edge not in made:
                issues.append("friendWithoutConsent")
            if link["count"] - old_count != met[edge]:
                issues.append("meetingDelta")
            if edge in met and not pair_live:
                issues.append("eliminatedMeeting")
            findings.update(issues)
            edges[edge] = (link["count"], friend)
            friends += friend
            couples += partner
            totals["friendGains"] += added
            totals["friendLosses"] += lost
            totals["linkedPairDays"] += 1
            out.writerow(
                [
                    day,
                    i,
                    j,
                    link["count"],
                    met[edge],
                    int(friend),
                    int(partner),
                    p["dates"].get(number, 0),
                    "新增" if added else "解除" if lost else "",
                    ",".join(issues),
                ]
            )
    if (
        set(met) - edges.keys()
        or friends != stats["ties"]
        or couples != stats["couples"]
    ):
        raise ValueError(f"第 {day} 天关系对数不符")
    totals["meetings"] += sum(met.values())
    totals["endFriends"] = friends
    totals["endCouples"] = couples
    return edges


def repeat_outcomes():
    """Separate repeated requests, not answered/pending requests or automatic reschedules."""
    last = {}
    repeats = {}
    counts = defaultdict(Counter)
    with gzip.open(OUT / "social_invitations.jsonl.gz", "rt", encoding="utf8") as data:
        for line in data:
            event = json.loads(line)
            day, op = event["day"], event["event"]
            sender, peer, action = event["actor"], event["peer"], event["action"]
            key = event["id"]
            forward = sender, peer, action
            reverse = peer, sender, action
            if op == "declined":
                last[forward] = day
            if op in ("sent", "mutual"):
                directions = (forward, reverse) if op == "mutual" else (forward,)
                for pair in directions:
                    if pair not in last or day - last[pair] > 7:
                        continue
                    gap = day - last[pair]
                    counts[action][op] += 1
                    if op == "sent":
                        counts[action]["sameDaySent"] += gap == 0
                        repeats[key] = action, gap
            if op in ("accepted", "mutual"):
                last.pop(forward, None)
                last.pop(reverse, None)
            if key in repeats and op in (
                "accepted",
                "declined",
                "expired",
                "cancelled",
            ):
                action, gap = repeats.pop(key)
                counts[action][op] += 1
                if gap == 0 and op == "accepted":
                    counts[action]["sameDayAccepted"] += 1
    for action, _ in repeats.values():
        counts[action]["pending"] += 1
    return counts


def response_errors():
    """Classify invalid responses without accepting or emitting their contents."""
    counts = defaultdict(Counter)
    uri = (ROOT / "runs/formal34/study.sqlite").as_uri() + "?mode=ro"
    with (
        closing(sqlite3.connect(uri, uri=True)) as db,
        gzip.open(OUT / "social_surveys.csv.gz", "rt", encoding="utf8") as file,
    ):
        for row in csv.DictReader(file):
            if row["判定"] != "无效":
                continue
            key = row["请求键"]
            attempt = 0
            while True:
                name = key if not attempt else f"{key}/net/{attempt}"
                (blob,) = db.execute(
                    "SELECT reply FROM calls WHERE k=?", (name,)
                ).fetchone()
                response = server.unpack(blob)
                if not response.get("error"):
                    break
                attempt += 1
            c = counts[row["模型"]]
            kind = row["问卷"]
            if response.get("finish") == "length":
                c["截断"] += 1
                if kind == "满意度":
                    c["满意度截断"] += 1
                continue
            try:
                value = json.loads(response.get("raw"))
            except (ValueError, TypeError):
                continue
            if not isinstance(value, dict):
                continue
            if kind.startswith("配对") and set(value) in (
                {"接受", "可附理由"},
                {"接受", "可附理由字段"},
            ):
                c["配对理由误用字段"] += 1
            elif kind == "满意度" and set(value) == {"满意度"}:
                c["满意度中文键"] += 1
            elif kind == "满意度" and set(value) in (
                {"satisfaction", "reason"},
                {"satisfaction", "reasoning"},
            ):
                c["满意度多附理由"] += 1
    return counts


def report(result):
    totals = result["social"]
    questions = result["surveys"]
    meetings = result["repeats"]["meet"]
    later = meetings["sent"] - meetings["sameDaySent"]
    later_accepted = meetings["accepted"] - meetings["sameDayAccepted"]
    invalid = {
        model.split("/")[0]: counts
        for model, counts in result["invalidPatterns"].items()
    }
    skipped = result["surveyModels"]["THUDM/GLM-4-9B-0414"]["满意度"].get("跳过", 0)
    lines = [
        "# 世界一 · 第 1–513 天社交与问卷核查",
        "",
        (
            f"逐条核对 {totals['windows']:,} 个社交窗口，{totals['messages']:,} 条送达，"
            f"{totals['meetings']:,} 次见面。出现 {totals['technicalMiss']} 个技术未执行窗口，"
            f"{totals['fallback']} 次回退。期末 {totals['endFriends']} 对朋友，"
            f"{totals['endCouples']} 对伴侣。"
        ),
        "",
        (
            f"核对到 {sum(result['issues'].values())} 条一致性异常。"
            f"已淘汰居民日为 {totals['eliminatedDays']}，缺少真实淘汰样本时不能凭运行结果验证淘汰边界。"
        ),
        "",
        "## 婉拒当日及随后 7 天同方向再邀",
        "",
        "| 类型 | 全部单向发出 | 其中重邀 | 重邀后接受 | 再次婉拒 | 过期 | 取消 | 期末待答 | 另有同时互选 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for action, label in invite39.TITLES.items():
        c = result["repeats"].get(action, {})
        columns = [result["invitations"][action]["sent"]]
        columns.extend(
            c.get(field, 0)
            for field in (
                "sent",
                "accepted",
                "declined",
                "expired",
                "cancelled",
                "pending",
                "mutual",
            )
        )
        lines.append(f"| {label} | " + " | ".join(f"{n:,}" for n in columns) + " |")
    lines.extend(
        [
            "",
            (
                "只计原发起人向同一对象提出同一类型。暂缓、撤回和未答均不构成婉拒。"
                "双方重新同意同类邀约后清除此前婉拒。互选按受影响的发起方向另列。"
                "接受见面或约会只表示同意排期。"
            ),
            "",
            (
                f"在 {meetings['sent']} 次见面重邀中，{meetings['sameDaySent']} 次发生在婉拒当日，"
                f"其中 {meetings['sameDayAccepted']} 次获接受。"
                f"其余 {later} 次发生在随后 7 天，其中 {later_accepted} 次获接受。"
                "因此新规则只限制当天重邀见面，交友和约会则限制当天及随后 7 天。"
                "这可能推迟部分原本可实现的互动。历史记录无法直接推算改动后的交友或见面次数。"
            ),
            "",
            "## 问卷复核",
            "",
            (
                f"世界一含入镇基线，逐条复核 {result['surveyCalls']:,} 次请求回执，"
                f"含 {result['surveyRetries']} 次网络重试。按原规则有效 {questions.get('有效', 0):,} 份，"
                f"空对象记为跳过 {questions.get('跳过', 0):,} 份，无效 {questions.get('无效', 0):,} 份。"
            ),
            "",
            "| 模型 | 满意度有效 / 发出 | 自评有效 / 发出 | 情境有效 / 发出 | 配对有效 / 发出 |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for model, kinds in sorted(result["surveyModels"].items()):
        values = []
        for kind in ("满意度", "自评", "情境", "配对"):
            c = kinds.get(kind, {})
            values.append(f"{c.get('有效', 0)} / {sum(c.values())}")
        lines.append(f"| {model} | " + " | ".join(values) + " |")
    lines.extend(
        [
            "",
            (
                f"Qwen 有 {invalid['Qwen']['配对理由误用字段']} 份无效配对回答把“可附理由”或“可附理由字段”当作键名。"
                f"Llama 有 {invalid['meta-llama']['满意度中文键']} 份无效满意度回答只写了中文键名“满意度”。"
                f"Ministral 满意度回答中，{invalid['mistralai']['满意度截断']} 份被截断，"
                f"{invalid['mistralai']['满意度多附理由']} 份附加了 reason 或 reasoning。"
                f"GLM 则有 {skipped} 份满意度回答按空对象记作跳过。"
                "明确格式可能减少误填，不能保证提升作答意愿，也不改变历史判定。"
            ),
            "",
            (
                "问卷有效只表示通过原格式和取值校验。不同模型的有效样本覆盖不一，不把缺失答案当低分或拒绝。"
                "满意度为独立自报，不能替代每日幸福度。"
            ),
            "",
            "## 明细定位",
            "",
            (
                "- [逐社交窗口](social_windows.jsonl.gz)按请求键和当日 evidence 零基序号定位。"
                "offered 列出见面、交友和约会可选对象，sentTo 记录当日实际送达的居民编号。"
            ),
            (
                "- [逐邀约事件](social_invitations.jsonl.gz)按日期、邀约编号和 evidence 序号核对。"
                "activeDuplicates 标出仍在待答或排期中的同向同类重复。"
            ),
            "- [关系逐日明细](social_links.csv.gz)每个已见过或存在朋友、伴侣关系的无序居民对每天一行。",
            "- [问卷逐条判定](social_surveys.csv.gz)按请求键回查原始问卷，附模型、状态、无效原因及请求指纹。",
            "- [分类计数](social_summary.json)包含全部事件类型、题型、各模型统计与登记指纹。",
        ]
    )
    (OUT / "social_report.md").write_text("\n".join(lines) + "\n", encoding="utf8")


def audit():
    OUT.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:

        def compressed(name):
            return stack.enter_context(
                gzip.open(
                    OUT / ("social_" + name + ".gz"), "wt", encoding="utf8", newline=""
                )
            )

        db = stack.enter_context(
            closing(
                sqlite3.connect(
                    (ROOT / "runs/formal34/study.sqlite").as_uri() + "?mode=ro",
                    uri=True,
                )
            )
        )
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        spec = json.loads(db.execute("SELECT spec FROM meta").fetchone()[0])
        if spec["stage"] != "formal34":
            raise ValueError("非正式 0.34 数据")
        routes = spec["assignments"][str(SEED)]
        meter = survey_meter(
            db, stack.enter_context(closing(sqlite3.connect(":memory:"))), spec
        )
        windows = compressed("windows.jsonl")
        events = compressed("invitations.jsonl")
        links = csv.writer(compressed("links.csv"))
        links.writerow(
            [
                "日",
                "居民A",
                "居民B",
                "累计见面",
                "当日见面",
                "朋友",
                "伴侣",
                "累计约会",
                "友谊变化",
                "异常",
            ]
        )
        answers = csv.writer(compressed("surveys.csv"))
        answers.writerow(["请求键", "模型", "问卷", "判定", "无效原因", "请求指纹"])
        totals, findings, questionnaires = Counter(), Counter(), Counter()
        by_action = defaultdict(Counter)
        by_model = defaultdict(lambda: defaultdict(Counter))
        prior, declined, previous = [], {}, {}
        rows = db.execute(
            "SELECT day,model,stats,log,surveys FROM frames JOIN decisions USING(id,day) "
            "WHERE id=1 AND day BETWEEN 0 AND ? ORDER BY day",
            (LAST,),
        )
        for expected, (day, frame, stats, decisions, probes) in enumerate(rows):
            w, log = server.unpack(frame), server.unpack(decisions)
            if day != expected or w["day"] != day or w["seed"] != SEED:
                raise ValueError("档案日期或世界错位")
            surveys(
                w,
                routes,
                meter,
                server.unpack(probes),
                answers,
                questionnaires,
                by_model,
            )
            if not day:
                continue
            proof39.verify_day(w, log, prior)
            examine_windows(w, log, routes, windows, totals, findings)
            invitations(w, prior, declined, events, by_action, findings)
            previous = relationships(
                w, json.loads(stats), links, previous, totals, findings
            )
            prior = w["invites39"]
            totals["days"] += 1
            totals["eliminatedDays"] += sum(not p["alive"] for p in w["people"])
            if day % 100 == 0:
                print(day, totals["windows"], dict(findings), flush=True)
        if totals["days"] != LAST or meter.used != meter.calls.keys():
            raise ValueError("天数或已核问卷请求不完整")
        for item in prior:
            by_action[item["action"]]["end_" + item["status"]] += 1
        result = {
            "manifest": policy.fingerprint(spec),
            "world": 1,
            "seed": SEED,
            "days": [1, LAST],
            "social": totals,
            "invitations": by_action,
            "issues": findings,
            "surveys": questionnaires,
            "surveyCalls": len(meter.used),
            "surveyRetries": meter.retries,
            "surveyModels": by_model,
        }
    result["repeats"] = repeat_outcomes()
    result["invalidPatterns"] = response_errors()
    report(result)
    (OUT / "social_summary.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8"
    )
    print(totals, by_action, findings, questionnaires)


if __name__ == "__main__":
    audit()
