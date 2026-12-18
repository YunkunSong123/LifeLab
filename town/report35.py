"""Reconcile the frozen five-day diagnostic and independently coded letter texts."""

import json
import sqlite3
from collections import Counter
from contextlib import closing

from . import audit30, choice31, launch29, launch30, policy, probe35, server

OUT = launch30.ROOT / "output/probe35"
MODEL = {
    "Qwen/Qwen3-8B": "Qwen",
    "THUDM/GLM-4-9B-0414": "GLM",
    "ibm-granite/granite-4.2-8b": "Granite",
    "mistralai/ministral-8b-2512": "Ministral",
    "meta-llama/llama-3.1-8b-instruct": "Llama",
}
NAMES = choice31.DIRECT | choice31.GROUPS | choice31.SINGLE


def read(folder):
    path = (folder / "study.sqlite").as_uri() + "?mode=ro"
    db = sqlite3.connect(path, uri=True)
    db.execute("BEGIN")
    return db


def load(db, folder):
    spec = json.loads(db.execute("SELECT spec FROM meta").fetchone()[0])
    parent = launch29.read(folder / "formal30-before.json")
    if spec != launch29.read(folder / "manifest.json") or spec[
        "parent"
    ] != policy.fingerprint(parent):
        raise ValueError("登记或上级方案不符")
    if spec["runner"] != policy.fingerprint((folder / "probe35.py").read_text("utf8")):
        raise ValueError("分支运行程序不符")
    start, digest = probe35.initial()
    if (
        digest != spec["snapshot"]
        or spec["seed"] != start["seed"]
        or start["day"] != spec["start"]
    ):
        raise ValueError("起始快照不一致")
    days = [
        (server.unpack(w), server.unpack(log))
        for w, log in db.execute(
            "SELECT model,log FROM frames JOIN decisions USING(id,day) WHERE id=1 ORDER BY day"
        )
    ]
    return spec, start, days


def drafts(days):
    results = []
    for world, log in days:
        for key, row in sorted(log.items()):
            if not key.endswith("/social"):
                continue
            actor = int(key.split("/")[-2])
            record = row.get("confirmation33", {})
            draft = json.loads(
                record["draft"] if record else row["attempts"][-1]["raw"]
            )
            action = choice31.family(row["mapping"][draft["pick"]])
            text = draft.get("message", "")
            obs = json.loads(row["messages"][1]["content"])
            if "本人本次意愿" in obs:
                raise ValueError("自然场景不允许注入意愿")
            target = next(
                (
                    choice31.parse(step["raw"])
                    for step in row["phases31"]
                    if step["phase"] == "target" and "error" not in step
                ),
                {},
            )
            scope = record.get("scope34", {})
            results.append(
                {
                    "day": world["day"],
                    "actor": actor,
                    "model": MODEL[row["route"]],
                    "action": action,
                    "to": target.get("to", ""),
                    "text": text,
                    "code": policy.fingerprint(text)[:12] if text.strip() else "",
                    "role": scope.get("selected", ""),
                    "required": scope.get("required", ""),
                    "decision": record["checks"][0]["decision"] if record else "",
                    "result": row["receipt"].get("结果", ""),
                    "cancel": target.get("cancel"),
                    "errors": [s["error"] for s in row["phases31"] if "error" in s],
                }
            )
    return results


def blind(rows):
    texts = {item["code"]: item["text"] for item in rows if item["code"]}
    if len(texts) != len({item["text"] for item in rows if item["code"]}):
        raise ValueError("原文短码发生碰撞")
    return dict(sorted(texts.items()))


def save(name, data):
    (OUT / name).write_bytes(
        json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2).encode("utf8")
    )


def communication_audit(start, days):
    from runs.probe35c.town import mail35, settle35

    messages = mail35.trace(start, days)
    trades = settle35.trace(start, days)
    last = probe35.previous(start)
    observations = Counter()
    for world, log in days:
        counts, errors = audit30.check_day(world, log, last)
        if errors:
            raise ValueError(f"决策与记忆不符 {errors}")
        observations.update(counts)
    if messages["errors"] or trades["errors"]:
        raise ValueError("请检查逐笔通信或履约记录")
    return messages, trades, observations


def outcomes(days, rows, letters):
    from . import identity32

    by_actor = {(x["day"], x["actor"]): x for x in rows}
    agents = {
        int(k.split("/")[2]): MODEL[r["route"]]
        for _, log in days
        for k, r in log.items()
    }
    results = {key: Counter() for key in MODEL.values()}
    for row in rows:
        line = results[row["model"]]
        line["windows"] += 1
        if row["required"]:
            line["reviewed"] += 1
            if row["decision"] == "确认":
                line["accepted"] += 1
        if row["text"]:
            world, log = days[row["day"] - probe35.START - 1]
            key = f"{world['seed']}/{row['day']}/{row['actor']}/social"
            obs = json.loads(log[key]["messages"][1]["content"])
            try:
                identity32.check_direction(obs, row["action"], row["to"], row["text"])
            except ValueError as exc:
                row["posthoc"] = str(exc)
                if row["result"] == "已送达":
                    line["flagged"] += 1
    for letter in letters:
        draft = by_actor[letter["day"], letter["actor"]]
        letter.update(
            model=draft["model"],
            receiver=agents[letter["peer"]],
            posthoc=draft.get("posthoc", ""),
        )
        model = results[letter["model"]]
        if letter["status"] == "returned":
            model["returned"] += 1
            continue
        model["sent"] += 1
        model["withText"] += bool(letter["text"].strip())
        model["shown"] += bool(letter["fullyShown"])
        model["reverse"] += bool(letter["reverse"])
    return results


def main():
    from runs.probe35c.town import replay35

    OUT.mkdir(parents=True, exist_ok=True)
    with closing(read(probe35.FOLDER)) as db:
        spec, start, days = load(db, probe35.FOLDER)
        if not days or days[-1][0]["day"] != spec["end"]:
            raise ValueError("观察期尚未完成")
        replay = replay35.check(db, days, initial=start)
        if (
            not replay["ok"]
            or replay["pendingCalls"]
            or len(replay["worldReplays"]) != len(days)
        ):
            raise ValueError(f"请求或世界重放失败 {replay['errors'][:3]}")
    rows = drafts(days)
    messages, trades, observations = communication_audit(start, days)
    results = outcomes(days, rows, messages["letters"])
    records = launch29.read(launch30.ROOT / "plan/probe35-costs.json")
    if not (
        replay["fee"] == records["probe35c"]["cost"]
        and replay["calls"] == records["probe35c"]["count"]
    ):
        raise ValueError("已完成分支与历史账目不符")
    summary = {
        "simulation": spec,
        "replay": replay,
        "messages": messages["summary"],
        "trades": trades["summary"],
        "bySender": results,
        "audit": observations,
        "cost": records,
        "scope": Counter(x["decision"] for x in rows if x["required"]),
        "uniqueTexts": len(blind(rows)),
        "draftsFlaggedAfterReview": sum("posthoc" in x for x in rows),
    }
    save("summary.json", summary)
    save("通信.json", messages["letters"])
    save("履约.json", trades)
    save("社交选择.json", rows)
    report = [
        "| 发信模型 | 社交窗口 | 入队 | 有正文 | 完整展示 | 展示后收到反向通信 | 退回 | 事后标记的已送达通信 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for model, line in results.items():
        report.append(
            f"| {model} | {line['windows']} | {line['sent']} | {line['withText']} | {line['shown']} | {line['reverse']} | {line['returned']} | {line['flagged']} |"
        )
    print("\n".join(report))
    print(
        "重放通过",
        replay["worldReplays"],
        replay["verifiedWindows"],
        replay["verifiedCalls"],
    )


if __name__ == "__main__":
    main()
