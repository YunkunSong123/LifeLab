"""An isolated successor to the numbered trial. No paid request on import or by default."""

import hashlib
import json
import zipfile
from contextlib import contextmanager
from unittest.mock import patch

from .. import launch21, launch29, launch40, launch44, offline44, policy
from ..v45 import offline
from ..v46 import study as previous
from ..v47 import followup
from ..v47 import study as menu_study
from . import audit, session

ROOT = launch21.ROOT
OUTPUT = ROOT / "output" / "position48"
FOLDER = ROOT / "runs" / "formal48"
# The existing replay reader uses the probe44 prefix for a single-seed short trial.
TRIAL = ROOT / "runs" / "probe44_position48"
REGISTRATION = ROOT / "plan" / "formal48.json"
PREVIOUS = {
    **menu_study.PREVIOUS,
    menu_study.FOLDER: "unavailable-in-offline-distribution",
    followup.FOLDER: "unavailable-in-offline-distribution",
}


def candidate(plan):
    raise RuntimeError("Historical run unavailable in the offline distribution")


def archive_formal(folder, spec):
    # The 0.44 runner hard-codes the old registration name inside its ZIP.
    # Keep the new registration and its short-trial proof under their real paths.
    target = folder / "town-source.zip"
    if not target.exists():
        temporary = target.with_suffix(".tmp")
        files = [ROOT / "town" / f"{name}.py" for name in spec["source"]]
        files.extend([folder / "manifest.json", REGISTRATION, TRIAL / "verified.json"])
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in files:
                archive.write(path, path.relative_to(ROOT).as_posix())
        launch40.verify_archive(temporary, spec)
        temporary.replace(target)
    with zipfile.ZipFile(target) as archive:
        if json.loads(archive.read(REGISTRATION.relative_to(ROOT).as_posix())) != spec:
            raise ValueError("正式归档中的登记不符")
        proof = json.loads(archive.read((TRIAL / "verified.json").relative_to(ROOT).as_posix()))
        if policy.fingerprint(proof) != spec["validation48"]:
            raise ValueError("正式归档中的短试证明不符")


@contextmanager
def runtime():
    # Keep the frozen runner and all former registration paths unchanged outside this scope.
    original_archive = launch44.archive_sources

    def archive_sources(folder, spec):
        if folder == FOLDER:
            archive_formal(folder, spec)
        original_archive(folder, spec)

    with (
        session.protocol(),
        patch.object(launch44, "archive_sources", archive_sources),
        patch.object(launch44, "FOLDER", FOLDER),
        patch.object(launch44, "TRIAL", TRIAL),
        patch.object(launch44, "REGISTRATION", REGISTRATION),
    ):
        yield


def check_offline(plan, spec, seed):
    """Inject both kinds of retry into a real, interrupted and replayed local run."""
    original_verify = launch44.verification
    original_reply = offline44.simulate_reply
    inline = offline.inline_answer
    result = {}
    injected = []

    def simulator(route, body):
        content = body["messages"][1]["content"]
        if not content.startswith("{") or not (
            '"本人账本":' in content or '"服务选项":' in content
        ):
            return original_reply(route, body)
        obs = json.loads(content)
        if "服务选项" in obs:
            options = {item["服务"]: item["编号"] for item in obs["服务选项"]}
            actor = int(obs["本人"].split("#")[-1])
            selected = "日用品" if actor % 2 and "日用品" in options else offline.DECLINE
            answer = {"extra": options[selected]}
        elif "本人账本" in obs:
            if int(obs["本人"].split("#")[-1]) == 0 and obs["日"] == 1 and "今晚用餐" not in obs:
                if not injected:
                    injected.append("network")
                    return {"error": "ConnectionResetError"}
                if len(injected) == 1:
                    injected.append("format")
                    return receipt(route, {})
            answer = inline(obs)
            if "今晚用餐" in obs and "leisure" in obs["可选顶层字段及合法值"]:
                answer["leisure"] = obs["可选顶层字段及合法值"]["leisure"][0]["编号"]
        else:
            return original_reply(route, body)
        return receipt(route, answer)

    def receipt(route, answer):
        template = offline44.launch41.offline_reply(route, {"messages": [{}, {"content": ""}]})
        return dict(template, raw=policy.encode(answer))

    def verify(folder, trial):
        proof = original_verify(folder, trial)
        result.update(audit.analyze(folder, OUTPUT / "offline")[str(seed)])
        return proof

    with (
        runtime(),
        patch.object(launch44, "verification", verify),
        patch.object(offline44, "simulate_reply", simulator),
    ):
        proof = offline44.check(plan, spec, seed)
    totals = result["audit"]
    if (
        injected != ["network", "format"]
        or totals["transportErrors"] != 1
        or totals["answers"] != totals["windows"] + 1
        or totals["transmissions"] != totals["answers"] + 1
        or not proof["replay"]
        or proof["metrics"]["回退"]
    ):
        raise ValueError("离线重答、网络重试或回放核验失败")
    return dict(result, simulation=proof)


def verify_trial(trial):
    proof = launch44.verification(TRIAL, trial)
    proof["position48"] = audit.analyze(TRIAL, OUTPUT / "trial")
    return proof


def registration(spec):
    with launch21.exclusive(TRIAL):
        proof = verify_trial(launch44.trial_spec(spec))
        if launch29.read(TRIAL / "verified.json") != proof:
            raise ValueError("短试复核文件与重放不一致")
    registered = dict(
        spec,
        validatedBy=TRIAL.name,
        validation48=policy.fingerprint(proof),
        previousSpend={**spec["previousSpend"], TRIAL.name: proof["cost"]},
    )
    launch40.budget(registered)
    return registered
