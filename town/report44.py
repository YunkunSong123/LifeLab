"""Model and question diagnostics for closed days. No prompts or raw text in reports."""

import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing

from . import choice31, confirm33, server


def question(kind):
    for prefix in ("配对", "自评", "情境"):
        if kind.startswith(prefix):
            return prefix
    return kind


def phase_name(phase):
    return "reply" if phase.startswith("reply") else phase


def count_window(row, counts):
    slot = row["key"].split("/")[3]
    group = counts[slot]
    group["窗口"] += 1
    if confirm33.missed_fields(row):
        group["技术未执行窗口"] += 1
    if slot in ("work", "market"):
        wire = row["menu41"]["wire"]
        group["重答次数"] += len(wire) - 1
        group["一次通过"] += int(len(wire) == 1)
        fields = {**row["menu41"]["fields44"], "leisure": row["menu41"]["codes"]}
        final = choice31.parse(wire[-1]["raw"])
        for name, book in fields.items():
            if book:
                field = counts[slot + "/" + name]
                field["展示"] += 1
                field["末答填写"] += int(name in final)
                field["末答用有效编号"] += int(str(final.get(name)) in book)
    for step in row.get("phases31", ()):
        field = counts["social/" + phase_name(step["phase"])]
        if step["attempt"] == 1:
            field["题数"] += 1
            field["一次通过"] += int("error" not in step)
        else:
            field["重答次数"] += 1
        if "error" in step:
            field["未通过次数"] += 1
    for check in row.get("confirmation33", {}).get("checks", ()):
        field = counts["confirm/" + check["field"]]
        field["核对"] += 1
        field[check["decision"]] += 1
        field["重答次数"] += max(0, len(check["attempts"]) - 1)


def summarize(folder, spec):
    counts = defaultdict(lambda: defaultdict(Counter))
    closed = {}
    path = (folder / "study.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(path, uri=True)) as db:
        db.execute("BEGIN")
        if json.loads(db.execute("SELECT spec FROM meta").fetchone()[0]) != spec:
            raise ValueError("统计与登记版本不符")
        for seed, day, decisions, surveys in db.execute(
            "SELECT seed,day,log,surveys FROM decisions JOIN worlds USING(id) ORDER BY id,day"
        ):
            closed[str(seed)] = day
            for row in server.unpack(decisions).values():
                count_window(row, counts[row["route"]])
            routes = spec["assignments"][str(seed)]
            for actor, records in server.unpack(surveys).items():
                for item in records:
                    group = counts[routes[int(actor)]]["probe/" + question(item["kind"])]
                    group["题数"] += 1
                    group[item["status"]] += 1
        for key, model, blob in db.execute("SELECT k,model,reply FROM calls"):
            seed, day, _, slot, kind, *_ = key.split("/")
            if int(day) > closed.get(seed, -1):
                continue
            if slot == "probe":
                name = "probe/" + question(kind)
            elif kind == "confirm":
                name = "confirm/" + key.split("/")[5]
            elif slot == "social":
                name = "social/" + phase_name(kind)
            else:
                name = slot
            stats = counts[model][name]
            receipt = server.unpack(blob)
            stats["请求"] += 1
            stats["截断"] += int(receipt.get("finish") == "length")
            stats["传输错误"] += int(bool(receipt.get("error")))
            stats["输入词元"] += receipt.get("input", 0) or 0
            stats["输出词元"] += receipt.get("output", 0) or 0
    return {model: dict(group) for model, group in counts.items()}
