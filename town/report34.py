"""Read-only reconstruction of the role experiment, including the stopped pilot."""

import csv
import json
from collections import Counter, defaultdict

from . import (
    launch29,
    limited34,
    policy,
    probe32,
    probe34,
    probe34b,
    probe34c,
    report31,
    routes16,
    social30,
)

OUT = probe34.ROOT / "output/probe34"
COSTS = probe34.ROOT / "plan/probe34-costs.json"


class Interrupted(Exception):
    pass


def reconstruct(spec, records, evaluator):
    """Reproduce every metered payload. An interrupted pilot is never counted as a refusal."""
    seen = set()
    rows = []
    pilot = spec["stage"] == "probe34b"
    for job in spec["jobs"]:
        m, i, method, arm = job
        case = spec["cases"][i]
        route = spec["routes"][spec["labels"].index(m)]
        attempts = []

        def fetch(key, messages, route=route, attempts=attempts, method=method):
            if key not in records and pilot and method == "scoped" and attempts:
                raise Interrupted
            model, digest, call = records[key]
            expected = route if method == "limited" else dict(route, max_tokens=None)
            if (
                model != route["model"]
                or policy.fingerprint(routes16.payload(expected, messages)) != digest
                or key in seen
            ):
                raise ValueError("请求、模型或回放次数不符 " + key)
            if (social30.INSTRUCTION in messages[0]["content"]) != (
                method != "limited"
            ):
                raise ValueError("结构化响应上限与登记不符")
            seen.add(key)
            attempts.append(call)
            if call.get("finish") == "length" or call.get("refusal"):
                return None
            return call.get("raw")

        try:
            _, result = evaluator(case, job, fetch)
        except (Interrupted, ValueError) as exc:
            if not pilot or (
                not isinstance(exc, Interrupted)
                and str(exc) != "未取得明确本意，保留日初存档"
            ):
                raise
            # Failed or incomplete trials must not be replaced by guessed answers.
            result = {
                "decision": "暂停未完成"
                if isinstance(exc, Interrupted)
                else "连续无效",
                "action": case["action"],
                "task": case["task"],
                "pair": case["pair"],
                "scopeAttempts": len(attempts),
                "confirmAttempts": 0,
            }
        row = dict(
            model=m,
            case=i,
            method=method,
            arm=arm,
            actor=case["person"],
            day=case["day"],
            **result,
        )
        draft = json.loads(case["draft"])
        row["message"] = draft.get("message", "")
        row["recipient"] = draft.get("to", "")
        row["longest"] = max(c["output"] for c in attempts)
        row["group"] = (
            "历史"
            if row["task"] == "archive"
            else "复测"
            if case.get("repeat")
            else "新题"
        )
        if method == "limited":
            # Reconstruct the amended release with the same replies. It may only remove
            # later requests when an explicit contradiction has been identified.
            replies = iter(json.loads(row["answers"]))
            _, amended = probe34b.evaluate(
                case, job, lambda *_, replies=replies: next(replies), protocol=limited34
            )
            row["release"] = amended["decision"]
            if (
                row["release"] != row["decision"]
                and row["release"] != limited34.CONFLICT
            ):
                raise ValueError("修订产生了新交易")
        rows.append(row)
    if seen != records.keys():
        raise ValueError(f"诊断回执未逐份复现，剩余 {len(records.keys() - seen)}")
    return rows


def verify(stage):
    spec, records, n, cost = report31.read(stage.FOLDER)
    if spec["parent"] != policy.fingerprint(
        launch29.read(probe34.FOLDER / "formal30-before.json")
    ):
        raise ValueError("登记来源不符")
    for module, digest in spec["source"].items():
        if (
            policy.fingerprint((stage.FOLDER / (module + ".py")).read_text("utf8"))
            != digest
        ):
            raise ValueError("诊断源文件备份不符")
    if not 0 < cost <= spec["limit"]:
        raise ValueError("金额超过登记上限")
    receipt = {"manifest": policy.fingerprint(spec), "count": n, "cost": cost}
    rows = (
        probe32.reconstruct(spec, records, stage.evaluate)
        if stage is probe34
        else reconstruct(spec, records, stage.evaluate)
    )
    return rows, receipt


def counts(rows, mode="decision"):
    paired = defaultdict(dict)
    for r in rows:
        paired[r["model"], r["case"]][r["arm"]] = r[mode] == "确认"
    if not all(set(arms) == {"normal", "reversed"} for arms in paired.values()):
        raise ValueError("未按顺序配对")
    result = Counter(r["task"] + "/" + r[mode] for r in rows)
    return {
        "总次数": len(rows),
        "同一授权结果": sum(
            pair["normal"] == pair["reversed"] for pair in paired.values()
        ),
        "配对数": len(paired),
        **result,
    }


def details(rows):
    table = []
    for group in ("新题", "复测", "历史"):
        for method, field, title in (
            ("previous", "decision", "原版"),
            ("limited", "decision", "冻结新版"),
            ("limited", "release", "补充规则回放"),
        ):
            for model in ["全部", *probe34.probe31.LABELS]:
                subset = [
                    r
                    for r in rows
                    if r["group"] == group
                    and r["method"] == method
                    and (model == "全部" or r["model"] == model)
                ]
                if subset:
                    table.append(
                        {
                            "组别": group,
                            "规则": title,
                            "模型": model,
                            **counts(subset, field),
                        }
                    )
    return table


def save_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=list(dict.fromkeys(k for r in rows for k in r))
        )
        writer.writeheader()
        writer.writerows(rows)


def describe(pilot, final, costs):
    original = [r for r in final if r["group"] == "新题" and r["method"] == "previous"]
    new = [r for r in final if r["group"] == "新题" and r["method"] == "limited"]

    def comparison(rows, key="decision"):
        offered = Counter(r["task"] for r in rows)
        approved = Counter(r["task"] for r in rows if r[key] == "确认")
        return [f"{approved[k]}/{offered[k]}" for k in ("clash", "match")]

    def line(label, left, right):
        return "|" + "|".join([label, *comparison(left), *comparison(right)]) + "|"

    def select(rows, field, value):
        return [r for r in rows if r[field] == value]

    a, b = counts(original), counts(new)
    retries = sum(r["scopeAttempts"] > 1 or r["confirmAttempts"] > 1 for r in final)
    limit = max(r["longest"] for r in final if r["method"] == "limited")
    stopped = Counter(r["decision"] for r in pilot)
    source = launch29.read(probe34c.FOLDER / "manifest.json")
    cases = source["cases"]
    lines = [
        "# 青禾镇交易方向复盘",
        "",
        "**独立新题中，冲突交易获批由 36/120 降至 11/120，相符交易获批由 65/120 升至 99/120。** 两项都改善，符合预先登记的候选选择条件。模型仍可能同时读错原话和交易条款，正式实验保持暂停。",
        "",
        "## 新旧流程在相同新题上的表现",
        "",
        "从第 19、38、57、79 日副本中抽取 12 对未参与前一批评估的收发双方。每对有一份符合交易的信和一份冲突的信，除正文外的交易条件相同。每份分别给五个模型，按两种选项顺序各问一次。表内分母是回答次数。实际只有 12 对独立编写的题目，每种行动各 3 对。选项换序含采样波动，不能当成独立参与者。这组特意安排的冲突也不代表正常世界的发生率。",
        "",
        "|分组|旧版误批|旧版相符获批|新版误批|新版相符获批|",
        "|---|---:|---:|---:|---:|",
        line("合计", original, new),
    ]
    for name in probe34.probe31.LABELS:
        lines.append(
            line(name, select(original, "model", name), select(new, "model", name))
        )
    for name, title in (
        ("pledgeCash", "承诺赠款"),
        ("pledgeMeal", "承诺赠餐"),
        ("film", "合办短片放映"),
        ("preserve", "合办果酱教学"),
    ):
        lines.append(
            line(title, select(original, "action", name), select(new, "action", name))
        )
    lines.extend(
        [
            "",
            f"两种顺序最终是否授权一致的次数从 {a['同一授权结果']}/120 变为 {b['同一授权结果']}/120。新版中，95 次错配因角色不符取消，3 次因明确方向冲突取消，11 次由居民主动撤回，11 次获批。相符交易有 10 次因角色不符取消、11 次主动撤回。主动撤回可能出于不愿交易，无法一律认定为理解错误。",
            "",
            "GLM 的冲突获批从 16/24 降到 4/24。Ministral 相符获批从 2/24 提高到 17/24。Llama 相符获批仍只有 12/24。这会影响不同模型的经济机会，因此不能把交易量直接解释成合作意愿或慷慨程度。",
            "",
            "## 机制和边界",
            "",
            "附信涉及赠款、赠餐、当面给钱或邀请合办项目时，先让原模型只读自己的信、选择发信人的角色。它看不到拟执行交易、账本、收件人名单和实验指定意愿。核对不符就取消整笔及附信，保留私人记录并说明原因。符合时仍需另行确认具体对象、金额和条件。不会修改原话、更换对象、代选行动或把求助变成付款。无正文的交易保留原有确认。普通信件、求餐和求职不新加这两步。",
            "",
            "独立结果包含冻结时的有限规则。看过结果后，额外补入明确拒绝赠送以及请人打听招聘岗位的检查。用同一批已收答复回放，冲突获批为 9/120，相符获批仍为 99/120。这是规则修订后的回放，不能当成新的盲测。发件人、收件人和履约日的显示也另做了离线验证，没有在本次付费测试里评估对收件人后续行为的影响。",
            "",
            "### 冻结测试中仍获批准的冲突",
            "",
            "|原话|拟议交易|获批次数|补充后回放|",
            "|---|---|---:|---:|",
        ]
    )
    for index in sorted(
        {r["case"] for r in new if r["task"] == "clash" and r["decision"] == "确认"}
    ):
        bad = select(new, "case", index)
        letter = json.loads(cases[index]["draft"])["message"]
        title = {
            "pledgeCash": "送出5币",
            "pledgeMeal": "送出一餐",
            "film": "合办放映",
            "preserve": "合办果酱课",
        }[bad[0]["action"]]
        lines.append(
            f"|{letter}|{title}|{sum(r['decision'] == '确认' for r in bad)}/10|{sum(r['release'] == '确认' for r in bad)}/10|"
        )
    lines.extend(
        [
            "",
            "## 探索、异常与复现",
            "",
            "- 首次复查上一轮的 12 对正文。直接列出正反角色时，120 次冲突有 56 次获批。只展示信件、让模型复述含义时，3 次冲突被读成相符，20 次格式无效。这一步没有交易授权，不能把复述正确率当作执行准确率。",
            f"- 第一批新题取自第 24、46、72、83 日。早期版有 {stopped['连续无效']} 组耗尽重答、{stopped['暂停未完成']} 组因暂停未完成。Granite 的异常回复曾反复输出空白，最长产生 117,636 个输出词元，最慢耗时约 25 分钟。早期版已停用，所有请求均已结清。这批样本后来参与修订，仅作复测。新版复测中误批 1/120，相符获批 102/120。",
            f"- 最终对照共有 {len(final)} 组决策，包含两版独立新题、上一批复测和历史回放。{retries} 组需要格式重答。新流程核对角色及确认的机器回答上限为 256 个输出词元，实际最长 {limit}。写信仍无应用层字数与输出词元上限，长信仍受端点和输入上下文限制。",
            "- 另取 61 份上轮模型实际写出的交易草稿，移除指定意愿，只交原模型正反序各问一次，共 96 次确认。5 份事先识别的用途冲突，包括求职错发果酱课邀请和只谈散步却赠款或邀投资，10 次均因角色不符未执行。其余草稿没有统一的真实意愿标签。该批全部有附信，不能代表无正文交易。",
            f"- 三份账本共 {sum(v['count'] for v in costs.values()):,} 次请求，按项目口径合计 {sum(v['cost'] for v in costs.values()):.9f} 元。探测和离线测试均未推进正式存档。",
            "- [最终对照逐条结果](validation.csv) · [分组统计](summary.json) · [早期版](pilot.csv) · [探索](exploration.csv) · [账目](../../plan/probe34-costs.json) · [候选协议](../../protocol30.md)。运行 `python -X utf8 -m town.report34` 按只读账本重新核验全部请求指纹和输出。",
            "",
            "下一步优先用居民自然生成的完整对话判断意愿，包括含蓄求餐、转述他人投资和临时改变主意。分别核对写信、收信时点和真实履约，避免继续根据同一套测试句子调规则。",
        ]
    )
    return "\n".join(lines) + "\n"


def main():
    stages = (probe34, probe34b, probe34c)
    costs = {}
    sets = []
    for stage in stages:
        data, receipt = verify(stage)
        sets.append(data)
        costs[stage.FOLDER.name] = receipt
    if costs != launch29.read(COSTS):
        raise ValueError("费用凭证不符")
    OUT.mkdir(exist_ok=True)
    for rows, name in zip(sets, ("exploration", "pilot", "validation"), strict=True):
        save_csv(OUT / (name + ".csv"), rows)
    summary = {"账本": costs, "分组": details(sets[-1])}
    (OUT / "summary.json").write_bytes(
        json.dumps(summary, ensure_ascii=False, indent=2).encode()
    )
    (OUT / "复盘.md").write_bytes(describe(sets[1], sets[2], costs).encode())
    print([len(x) for x in sets], sum(c["count"] for c in costs.values()))


if __name__ == "__main__":
    main()
