"""Fresh worlds under the revised work and invitation protocols, with one cumulative budget."""

import hashlib
import json
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from .. import engine, launch21, launch40, launch44, server
from ..pilot49 import __main__ as pilot
from ..v45 import layout
from ..v48 import study
from ..v48b import retry
from ..v48c import market, recovery
from ..v48d import single_invitation_retries
from ..v49 import protocol
from . import checks

ROOT = launch21.ROOT
FOLDER = ROOT / "runs/formal49a"
TRIAL = ROOT / "runs/probe44_occupation49a"
OUTPUT = ROOT / "output/occupation49a"
REGISTRATION = ROOT / "plan/formal49a.json"
original_verify = study.verify_trial


def candidate(plan):
    proof = pilot.run(plan, verify=True)
    result = checks.evaluate(proof)
    if not result["passed"]:
        raise ValueError(f"未通过独立小测，不能启动 {result['checks']}")
    spec = pilot.base(plan)
    spec["stage"] = FOLDER.name
    spec["previousSpend"][pilot.FOLDER.name] = proof["cost"]
    spec["pilot49"] = {"proof": proof, "checks": result}
    spec["decisionProtocol"]["career49"] = {
        "balancedInterests": True,
        "income": "labor share of yield and marginal new-hire quote",
        "load": "actual shift, last six calendar days including rest and repeated jobs",
        "receipts": "on completed shifts only",
    }
    for path in sorted(Path(__file__).parent.glob("*.py")):
        spec["source"][f"v49a/{path.stem}"] = hashlib.sha256(path.read_bytes()).hexdigest()
    launch40.budget(spec)
    return spec


def audit_careers(folder, days):
    totals = Counter()
    with recovery.read_only(folder) as db:
        db.execute("BEGIN")
        data = db.execute(
            "SELECT day,model,log FROM frames JOIN decisions USING(id,day) "
            "WHERE id=1 AND day BETWEEN 1 AND ? ORDER BY day",
            (days,),
        )
        for day, frame, log in data:
            world = server.unpack(frame)
            records = server.unpack(log)
            totals["days"] += 1
            for person in world["people"]:
                if not person["alive"] or person["born"] >= day:
                    continue
                minutes = person["minutes"].get("工作", 0)
                shift = person.get("shift49")
                if bool(minutes) != bool(shift):
                    raise ValueError("职业反馈和实际出勤不一致")
                if shift:
                    if (
                        shift["工时"] * 60 != minutes
                        or shift["实际产出"] != person["units"]
                        or shift["职业"] not in engine.JOBS
                    ):
                        raise ValueError("职业产出或出勤时长不符")
                    totals["shifts"] += 1
                key = f"{world['seed']}/{day}/{person['id']}/work"
                if key not in records:
                    continue
                row = records[key]
                obs = json.loads(row["messages"][1]["content"])
                if row["receipt"].get("工作体验") != shift or "工作体验" not in obs:
                    raise ValueError("工作体验没有送达")
                for item in obs["选项"]:
                    is_job = row["mapping"][item["编号"]].startswith("job")
                    if is_job != ("常规班估算" in item):
                        raise ValueError("职业估算与选项不匹配")
                    totals["previews"] += is_job
                totals["work"] += 1
                totals["firstValid"] += row["answerNumber"] == 1
    if totals["days"] != days or not totals["previews"] or not totals["shifts"]:
        raise ValueError("未覆盖职业菜单与真实出勤")
    return dict(totals)


def verify_trial(trial):
    proof = original_verify(trial)
    proof["career49"] = audit_careers(TRIAL, trial["days"])
    if proof["daily40"]["total"]["技术未执行窗口"] or proof["metrics"]["回退"]:
        raise ValueError("短试出现技术未执行或系统回退")
    return proof


@contextmanager
def version(spec):
    # Retain 0.48c's wording, without its old trial-only receipt import or credit.
    with (
        retry.protocol(),
        patch.object(layout, "question", market.question),
        single_invitation_retries(),
        protocol.careers(),
        patch.object(launch44, "remaining_trial_budget", lambda spec: launch44.TRIAL_CAP),
        patch.multiple(
            study,
            candidate=lambda plan: spec,
            verify_trial=verify_trial,
            OUTPUT=OUTPUT,
            FOLDER=FOLDER,
            TRIAL=TRIAL,
            REGISTRATION=REGISTRATION,
        ),
    ):
        yield
