"""Recompute paired comparisons from verified first replies only, without network access."""

import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing

from .. import admit21, launch29, launch40, launch44, policy, server
from . import followup, probe

VERSIONS = ("old", "new", "inline")


def read(folder, output):
    data = launch29.read(output / "results.json")
    proof = launch29.read(folder / "verified.json")
    if (len(data) != proof["count"] or policy.fingerprint(data) != proof["results"]
            or launch40.database_hash(folder) != proof["database"]):
        raise ValueError("已核验数据有变化")
    return data, proof


def ordered_pairs(rows, version):
    return [(r[version + "0"], r[version + "1"]) for r in rows if version + "0" in r]


def controls(rows, variant):
    return [(r["new" + r[variant]["first"]], r[variant]) for r in rows]


def paired(pairs):
    valid = [(a, b) for a, b in pairs if a["valid"] and b["valid"]]
    count = Counter()
    for a, b in valid:
        left, right = (row["pick"] not in ("0", "pass") for row in (a, b))
        count["左侧补货"] += left
        count["右侧补货"] += right
        count["不补转补"] += not left and right
        count["补转不补"] += left and not right
        count["改变是否补货"] += left != right
        count["改变具体选项"] += a["pick"] != b["pick"]
        count["选一份"] += int(a["pick"] == "1") + int(b["pick"] == "1")
    return {"总对数": len(pairs), "两次均有效": len(valid), **count}


def work_stats(rows, tasks):
    result = {}
    for version in VERSIONS:
        valid = [r for r in rows if r[version]["valid"]]
        values = [r[version] for r in valid]
        result[version] = {
            "题数": len(rows),
            "有效": len(values),
            "主行动首项": sum(x["pick"] == x["first"] for x in values),
            "具体职业": sum(x["pick"].startswith("job") for x in values),
            "休闲首项含不指定": sum(
                x["leisure"] == next(iter(tasks[x["key"]].form.leisure.values())) for x in values
            ),
        }
    return result


def summarize(group, tasks):
    market = [r for k, r in group.items() if k.endswith("/market")]
    work = [r for k, r in group.items() if k.endswith("/work")]
    day1 = [r for r in work if r["old"]["key"].split("/")[1] == "1"]
    valid = [r for r in day1 if all(r[v]["valid"] for v in VERSIONS)]
    stable = [r for r in valid if r["initial"]["valid"]]
    shared = [r for r in market if "inline0" in r]
    hungry = [r for r in shared if r["old0"]["hungry"]]
    stocked = []
    multiple = []
    for r in shared:
        view = tasks[r["new0"]["key"]].view
        obs = json.loads(view.messages[1]["content"])
        if obs["今晚用餐"]["家中可吃餐数"] >= 3:
            stocked.append(r)
        if "2" in view.mapping.values():
            multiple.append(r)
    services = [r["service"] for r in market if "service" in r]
    return {
        "工作第1天": work_stats(day1, tasks),
        "工作含Llama第2至3天": work_stats(work, tasks),
        "工作第1天三版均有效": work_stats(valid, tasks),
        "工作第1天含历史原答均有效": {
            "题数": len(stable),
            "相对本次原版主行动变化": {
                v: sum(r[v]["pick"] != r["old"]["pick"] for r in stable)
                for v in ("initial", "new", "inline")
            },
        },
        "晚市换序": {v: paired(ordered_pairs(market, v)) for v in VERSIONS},
        "晚市三版交集": {v: paired(ordered_pairs(shared, v)) for v in VERSIONS},
        "交集中晚市前零餐且空柜": {v: paired(ordered_pairs(hungry, v)) for v in VERSIONS},
        "交集中家中至少三餐": {v: paired(ordered_pairs(stocked, v)) for v in VERSIONS},
        "交集中可选两份以上": {v: paired(ordered_pairs(multiple, v)) for v in VERSIONS},
        "拆题原样重问": paired(controls(market, "newRepeat")),
        "拆题只换编号": paired(controls(market, "newCodes")),
        "独立服务题": {
            "题数": len(services),
            "有效": sum(x["valid"] for x in services),
            "选择首项": sum(x.get("pick") == x["first"] for x in services),
            "选择分布": Counter(x.get("pick", "无效") for x in services),
        },
    }


def main():
    data, first = read(probe.FOLDER, probe.OUTPUT)
    extra, second = read(followup.FOLDER, followup.OUTPUT)
    labels = {r["model"]: r["label"].split()[0] for r in admit21.plan21()["models"]}
    groups = defaultdict(lambda: defaultdict(dict))
    tasks = {q.key: q for q in probe.tasks()}
    for records, followup_run in ((data, False), (extra, True)):
        for row in records:
            key, version = row["key"].rsplit("/", 1)
            if followup_run:
                # The follow-up reuses the same task identifiers in a separate DB.
                if version not in groups["合计"][key] or not version.startswith("new"):
                    raise ValueError("找不到配对的原题")
                version = version.replace("new", "inline")
            for label in (labels[row["model"]], "合计"):
                target = groups[label][key]
                if version in target:
                    raise ValueError("重复观测")
                target[version] = row
    if launch40.database_hash(launch44.TRIAL) != probe.DATABASE:
        raise ValueError("历史对照已变化")
    uri = (launch44.TRIAL / "study.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        log = server.unpack(db.execute("SELECT log FROM decisions WHERE day=1 AND id=1").fetchone()[0])
        for k, row in log.items():
            if k.endswith("/work"):
                initial = tasks[k + "/old"].result(row["menu41"]["wire"][0]["raw"])
                for label in (labels[row["route"]], "合计"):
                    groups[label][k]["initial"] = initial
    report = {label: summarize(groups[label], tasks) for label in [*labels.values(), "合计"]}
    report["费用"] = {
        "两轮估算": round(first["cost"] + second["cost"], 10),
        "累计预算剩余": second["remaining"],
        "含上次短试": round(launch44.TRIAL_CAP - launch29.read(
            followup.FOLDER / "manifest.json"
        )["cap"] + second["cost"], 10),
    }
    path = probe.OUTPUT / "同状态对照数据.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), "utf8")
    print(path, report["费用"])


if __name__ == "__main__":
    main()
