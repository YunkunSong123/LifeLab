"""Dry-run the numbered menus through the normal journal and full-day replay."""

import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from . import (
    admit21,
    launch21,
    launch28,
    launch40,
    menu41,
    meter21,
    policy,
    replay35,
    routes16,
    server,
)


def simulate(journal, plan, meter):
    """A new journal must opt in from day one. Never reinterpret a 0.34 checkpoint."""
    spec = json.loads(journal.db.execute("SELECT spec FROM meta").fetchone()[0])
    if spec.get("decisionProtocol", {}).get("numberedMenus") != 41:
        raise ValueError("旧实验禁止切换菜单")
    settings = launch40.SETTINGS
    if spec["decisionProtocol"].get("choice44"):
        if not all(spec["decisionProtocol"].get(k) for k in ("balance42", "balance43")):
            raise ValueError("编号选择44需要明确登记完整的规则与菜单")
        settings = {**settings, "choice44": True}
    if spec["decisionProtocol"].get("balance42"):
        settings = {**settings, "balance42": True}
    if spec["decisionProtocol"].get("balance43"):
        settings = {**settings, "balance42": True, "balance43": True}
    with menu41.menu_rules():
        launch28.simulate(
            journal,
            plan,
            meter,
            session_type=menu41.MenuSession,
            settings=settings,
            stage=spec["stage"],
        )


def offline_reply(route, body):
    """Synthetic mechanical choices only, including an intentionally bad leisure field."""
    content = body["messages"][1]["content"]
    if "刚到一座陌生小镇" in content:
        answer = {"回答": "离线检验"}
    elif content.startswith("{") and "本人账本" in content:
        obs = json.loads(content)
        fields = obs["可选顶层字段及合法值"]
        actor = int(obs["本人"].rsplit("#", 1)[-1])
        choices = obs["选项"]
        skip = next(row for row in choices if row["行动"].startswith("本次不参与"))
        jobs = [
            row
            for row in choices
            if "按当前余额预计自营小时" in row or "预计常规自营小时" in row
        ]
        choice = jobs[actor % len(jobs)] if jobs and actor % 3 != 1 else skip
        answer = {"pick": choice["编号"]}
        if "hours" in fields and choice in jobs:
            answer["hours"] = fields["hours"][(actor // 3) % len(fields["hours"])]
        if "备货规则" in obs:
            first = next(
                (
                    item
                    for item in choices
                    if "买1份" in item["行动"] or "取一份" in item["行动"]
                ),
                None,
            )
            if first:
                answer["pick"] = first["编号"]
            if "技能课" in fields.get("extra", []) and actor % 4 == 0:
                if not first:
                    answer["pick"] = next(
                        item["编号"] for item in choices if "不补食材" in item["行动"]
                    )
                answer["extra"] = "技能课"
        if "leisure" in fields:
            target = fields["leisure"][actor % len(fields["leisure"])]
            answer["leisure"] = target["编号"]
            if obs["日"] == 1 and actor == 0:
                answer["leisure"] = "工匠"
    else:
        answer = {"action": "本次不参与"}
    return {
        "model": route["model"],
        "provider": routes16.PROVIDERS.get(route.get("provider"), "SiliconFlow"),
        "input": 1000,
        "output": 12,
        "reasoning_tokens": 0,
        "cost": None,
        "finish": "stop",
        "raw": policy.encode(answer),
    }


def offline(seed, *, balanced=False, revised43=False):
    plan = admit21.plan21()
    plan["models"] = [
        dict(m, input_reserve=routes16.SOCIAL_INPUT) for m in plan["models"]
    ]
    spec = {
        "stage": "offline41",
        "seed": seed,
        "start": 0,
        "end": 2,
        "cap": 10,
        "decisionProtocol": {"numberedMenus": 41},
    }
    if balanced or revised43:
        spec["stage"] = "offline43" if revised43 else "offline42"
        spec["decisionProtocol"]["balance42"] = True
    if revised43:
        spec["decisionProtocol"]["balance43"] = True
    with (
        tempfile.TemporaryDirectory() as temp,
        patch.dict(launch21.STAGES, {"formal": ([seed], spec["end"])}),
    ):
        journal = meter21.Journal(Path(temp) / "study.sqlite", spec)
        with closing(journal.db) as db:
            meter = launch28.ReliableMeter(
                journal, plan, spec["cap"], offline_reply, offline=True
            )
            simulate(journal, plan, meter)
            initial, *days = [
                (server.unpack(frame), server.unpack(log))
                for frame, log in db.execute(
                    "SELECT model,log FROM frames JOIN decisions USING(id,day) "
                    "WHERE id=1 ORDER BY day"
                )
            ]
            # replay35 verifies decision requests only. Leave admission surveys out.
            with closing(sqlite3.connect(":memory:")) as scratch, menu41.menu_rules():
                scratch.execute("CREATE TABLE meta(id,spec)")
                scratch.execute("INSERT INTO meta VALUES(1,?)", (policy.encode(spec),))
                scratch.execute(
                    "CREATE TABLE calls(k PRIMARY KEY,model,digest,fee,reply)"
                )
                scratch.executemany(
                    "INSERT INTO calls VALUES(?,?,?,?,?)",
                    db.execute(
                        "SELECT k,model,digest,fee,reply FROM calls WHERE k NOT LIKE '%/probe/%'"
                    ),
                )
                proof = replay35.check(scratch, days, initial=initial[0])
            if not proof["ok"] or proof["worldReplays"] != [1, 2]:
                raise ValueError(proof["errors"][:3])
            audit = days[0][0]["decisionAudit"]
            if audit.get("技术未执行/leisure") != 1:
                raise ValueError("未能隔离预设的非法休闲答案")
            return {
                "seed": seed,
                "replayed": proof["worldReplays"],
                "verifiedCalls": proof["verifiedCalls"],
                "verifiedWindows": proof["verifiedWindows"],
                "menus": sum(w["decisionAudit"]["个人活动可选"] for w, _ in days),
                "injectedInvalidLeisure": audit["技术未执行/leisure"],
            }


if __name__ == "__main__":
    print("离线模拟，全部回答来自本地测试，费用数值仅用于校验。")
    for world_seed in launch21.STAGES["formal"][0]:
        print(offline(world_seed))
