"""Exercise the real prompts, journal recovery and independent proof without a provider."""

import json
import re
import tempfile
from pathlib import Path
from unittest.mock import patch

from . import launch29, launch41, launch44, meter21, policy


def daily(obs):
    actor = int(obs["本人"].rsplit("#", 1)[-1])
    choices = obs["选项"]
    fields = obs["可选顶层字段及合法值"]
    skip = next(row for row in choices if row["行动"].startswith("本次不参与"))
    jobs = [
        row for row in choices
        if "按当前余额预计自营小时" in row or "预计常规自营小时" in row
    ]
    choice = jobs[actor % len(jobs)] if jobs else skip
    if "备货规则" in obs:
        choice = next(
            (row for row in choices if "买1份" in row["行动"] or "取一份" in row["行动"]),
            skip,
        )
    answer = {"pick": int(choice["编号"])}
    for field in ("leisure", "hours", "extra"):
        options = fields.get(field)
        if not options or (field != "leisure" and choice is skip):
            continue
        if field == "extra":
            options = [item for item in options if item["选项"] in ("日用品", "技能课")]
        if options:
            answer[field] = int(options[actor % len(options)]["编号"])
    return answer


def answer_for(text):
    if "刚到一座陌生小镇" in text:
        return {"回答": "离线检验"}
    if "\n待回应邀约\n" in text:
        page = text.split("\n待回应邀约\n")[1].split("\n本步")[0]
        accepted = int(re.search(r"([123]) 接受", text).group(1))
        return {str(json.loads(line)["编号"]): accepted for line in page.splitlines()}
    if text.startswith("{") and "本人账本" in text:
        return daily(json.loads(text))
    if "可选行动\n" in text:
        actions = {name: int(n) for n, name in re.findall(r"(?m)^(\d{2}) 【([^】]+)】", text)}
        day = int(re.search(r"(?m)^日 (\d+)", text).group(1))
        title = "见面" if day == 1 else "日常互动"
        return {"action": actions.get(title, actions["本次不参与"])}
    if text.startswith("已选行动 "):
        target = re.search(r"可选人物编号和姓名\n(\d+) ", text)
        answer = {"to": int(target.group(1))}
        if "日常互动" in text:
            for field in ("act", "mood"):
                answer[field] = int(re.search("\n" + field + r" (\d{2}) ", text).group(1))
        return answer
    if "decision" in text:
        return {"decision": "撤回"}
    raise ValueError("未识别的离线题型 " + text[:60])


def simulate_reply(route, body):
    answer = answer_for(body["messages"][1]["content"])
    receipt = launch41.offline_reply(route, {"messages": [{}, {"content": ""}]})
    return dict(receipt, raw=policy.encode(answer))


def check(plan, spec, seed):
    trial = launch44.trial_spec(spec, offline_seed=seed)
    with tempfile.TemporaryDirectory(prefix="LifeLab44-") as directory:
        folder = Path(directory)
        original = meter21.Journal.checkpoint
        before_restart = []
        after_restart = []

        class InterruptedBeforeCommit(Exception):
            pass

        def interrupt(journal, arm, world, log, surveys):
            if world["day"] == 2:
                raise InterruptedBeforeCommit
            original(journal, arm, world, log, surveys)

        def recorded(route, body):
            before_restart.append(policy.fingerprint(body))
            return simulate_reply(route, body)

        def resumed(route, body):
            after_restart.append(policy.fingerprint(body))
            return simulate_reply(route, body)

        with patch.object(meter21.Journal, "checkpoint", interrupt):
            try:
                launch44.dispatch(plan, trial, folder, simulator=recorded)
            except InterruptedBeforeCommit:
                pass
            else:
                raise AssertionError("未到达中断点")
        launch44.dispatch(plan, trial, folder, simulator=resumed)
        summary = launch29.read(folder / "summary.json")

        def forbid_repeat(*args):
            raise AssertionError("恢复时重复请求")

        launch44.dispatch(plan, trial, folder, simulator=forbid_repeat)
        proof = launch44.verification(folder, trial)
        if len(before_restart) + len(after_restart) != proof["calls"]:
            raise ValueError("中断恢复后的请求数与回执数不一致")
        if launch29.read(folder / "summary.json") != summary:
            raise ValueError("恢复后摘要改变")
        invitations = proof["invitations"]["total"]
        if not invitations["sent"] or not invitations["responded"]:
            raise ValueError("未覆盖邀约和回应")
        return {
            "seed": seed,
            "days": summary["天数"],
            "simulatedReceipts": proof["calls"],
            "beforeRestart": len(before_restart),
            "afterRestart": len(after_restart),
            "modelGroups": len(proof["choicesByModel"]),
            "metrics": proof["metrics"],
            "leisure": proof["daily40"]["total"],
            "invitations": invitations,
            "deliveredWithLabel": proof["traffic"]["total"]["deliveredWithLabel"],
            "replay": proof["replay"]["ok"],
            "repeatedRequests": 0,
        }
