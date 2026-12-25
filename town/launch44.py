"""New worlds only. The default command is a read-only readiness check."""

import argparse
import hashlib
import json
import zipfile
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from unittest.mock import patch

from . import (
    admit21, confirm33, launch21, launch28, launch29, launch30, launch40,
    launch43, menu41, policy, proof40, report44, routes16,
)

ROOT = launch21.ROOT
FOLDER = ROOT / "runs/formal44"
TRIAL = ROOT / "runs/probe44c"
REGISTRATION = ROOT / "plan/formal44.json"
SETTINGS = {**launch43.SETTINGS, "choice44": True}
CONTROL = "4992133f53a25df57b7ffa0cea230c00e95e0b0031ced84fd94e50cb7f5b747f"
CONTROL_DATABASE = "87f431389a6dedfea827a4109a5ecfa6a0d77199d16f5ef0e45ba33440c1b057"
TRIAL_DAYS = 3
TRIAL_CAP = 3
STOPPED_TRIALS = {
    "probe44": (
        "b95a441918c734f1cc0a1c9169686e312474ee64c995d64152ebc5cadfa94a81",
        "453015a9214cd96a06363d61b8e570032c2aa8fa651e2abd06bd9c69dd0221b5",
        0,
    ),
    "probe44b": (
        "763e768b1acae4b80ab4279df0aeaf8fd5ec1cb4ad3a4f19616e73c390b8bbdc",
        "b6f602ceb43031b1ebd629789d9cf74dc0046f21499cd8d12447fb2853d689b3",
        2,
    ),
}


def remaining_trial_budget(spec):
    spent = sum(spec["previousSpend"].get(name, 0) for name in STOPPED_TRIALS)
    return round(TRIAL_CAP - spent, 10)


def account_stopped_trials(spec):
    for name, (manifest, database, day) in STOPPED_TRIALS.items():
        folder = ROOT / "runs" / name
        trial = launch29.read(folder / "manifest.json")
        if (
            not (folder / "PAUSE").is_file()
            or policy.fingerprint(trial) != manifest
            or launch40.database_hash(folder) != database
            or trial["previousSpend"] != spec["previousSpend"]
            or trial["stage"] != name
            or trial["cap"] != remaining_trial_budget(spec)
        ):
            raise ValueError("已停止短试的封存或费用不符 " + name)
        launch40.verify_archive(folder / "town-source.zip", trial)
        _, cost = launch40.ledger(folder, trial, {1: day})
        if not 0 < cost <= trial["cap"]:
            raise ValueError("已停止短试费用越界")
        spec["previousSpend"][name] = cost


def candidate(plan):
    folder = launch40.FOLDER
    spec = launch29.read(launch40.REGISTRATION)
    if (
        not (folder / "PAUSE").is_file()
        or policy.fingerprint(spec) != CONTROL
        or launch40.database_hash(folder) != CONTROL_DATABASE
    ):
        raise ValueError("0.34 对照未暂停或已变化")
    launch40.verify_archive(folder / "town-source.zip", spec)
    # Includes 101 paid receipts from the unfinished day 514, with no state import.
    calls, cost = launch40.ledger(folder, spec, {1: 513, 2: 0})
    if (calls, cost) != (205065, 157.657782528):
        raise ValueError("对照回执或费用不符")
    current = launch30.specification(plan)
    for key, value in current.items():
        if key not in {
            "stage", "settings", "source", "previousSpend", "decisionProtocol",
            "correspondence",
        } and value != spec[key]:
            raise ValueError("对照实验条件发生变化 " + key)
    if not admit21.report()["通过"]:
        raise ValueError("模型准入检查失败")
    spec.pop("validatedBy")
    spec.update(
        stage=FOLDER.name,
        predecessor=CONTROL,
        source={
            file.stem: hashlib.sha256(file.read_bytes()).hexdigest()
            for file in sorted((ROOT / "town").glob("*.py"))
        },
        settings=SETTINGS,
        previousSpend={**spec["previousSpend"], folder.name: cost},
    )
    protocol = spec["decisionProtocol"]
    account_stopped_trials(spec)
    protocol.update(numberedMenus=41, balance42=True, balance43=True, choice44=True)
    protocol["choices"] = {
        "primaryDigits": 3,
        "singleChoicePrompt": True,
        "nullMeansOmittedOnlyWhenOptional": ["meet/outing", "date/outing", "mail/mood"],
        "repeatFoodQuantityAndConsequence": True,
        "optionDigits": 2,
        "stableOnRetry": True,
        "acceptExactLabels": True,
        "responseCodes": [1, 2, 3],
        "consent": list(confirm33.CHOICES),
        "satisfaction": {"field": "pick", "min": 0, "max": 10},
        "keepOptionalNarratives": True,
    }
    protocol["confirmation"]["social"] = sorted(confirm33.SOCIAL | {"refer", "jobLead"})
    protocol["invitations"]["actions"] = ["meet", "friend", "date", "home", "child"]
    launch40.budget(spec)
    return spec


def trial_spec(spec, *, offline_seed=None):
    seed = offline_seed if offline_seed is not None else launch21.STAGES["formal"][0][0]
    return {
        **spec,
        "stage": TRIAL.name if offline_seed is None else "offline44",
        "candidate": policy.fingerprint(spec),
        "seed": seed,
        "cap": remaining_trial_budget(spec) if offline_seed is None else TRIAL_CAP,
        "days": TRIAL_DAYS,
        "start": 0,
        "end": TRIAL_DAYS,
    }


def archive_sources(folder, spec):
    path = folder / "town-source.zip"
    member = f"runs/{folder.name}/manifest.json"
    if not path.exists():
        temporary = path.with_suffix(".tmp")
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
            for name in spec["source"]:
                source = f"town/{name}.py"
                archive.write(ROOT / source, source)
            archive.write(folder / "manifest.json", member)
            if spec["stage"] == FOLDER.name:
                archive.write(REGISTRATION, "plan/formal44.json")
                archive.write(TRIAL / "verified.json", f"runs/{TRIAL.name}/verified.json")
        launch40.verify_archive(temporary, spec)
        temporary.replace(path)
    launch40.verify_archive(path, spec)
    with zipfile.ZipFile(path) as archive:
        if json.loads(archive.read(member)) != spec:
            raise ValueError("归档与登记不符")


def dispatch(plan, spec, folder, *, simulator=None):
    offline = simulator is not None
    trial = spec["stage"] in (TRIAL.name, "offline44")
    expected = TRIAL if trial else FOLDER
    if offline != (spec["stage"] == "offline44") or (
        not offline and (folder != expected or spec["stage"] != expected.name)
    ) or (offline and folder.resolve().is_relative_to((ROOT / "runs").resolve())):
        raise ValueError("禁止混用离线、短试与正式目录")
    limit = launch40.budget(spec)
    with launch21.exclusive(folder):
        if (folder / "PAUSE").exists():
            raise ValueError("已暂停")
        if not offline and (folder / "summary.json").exists():
            raise ValueError("本阶段已完成")
        manifest = folder / "manifest.json"
        if manifest.exists():
            if launch29.read(manifest) != spec:
                raise ValueError("登记变化，禁止接写")
        else:
            with manifest.open("x", encoding="utf8") as stream:
                json.dump(spec, stream, ensure_ascii=False, indent=2)
        archive_sources(folder, spec)
        if offline:
            submit = simulator
        else:
            keys = routes16.credentials({route["service"] for route in plan["models"]})

            def submit(route, body):
                return routes16.submit(route, body, keys[route["service"]])

        runtime = dict(
            plan,
            models=[dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]],
        )
        stages = (
            patch.dict(launch21.STAGES, {"formal": ([spec["seed"]], TRIAL_DAYS)})
            if trial else nullcontext()
        )
        with menu41.menu_rules(), stages:
            launch28.run(
                runtime, spec, limit, submit, folder=folder,
                session_type=menu41.MenuSession, settings=SETTINGS, offline=offline,
            )


def verification(folder, trial):
    if not (folder / "summary.json").is_file():
        raise ValueError("短试尚未完成")
    calls, cost = launch40.ledger(folder, trial, {1: TRIAL_DAYS})
    if not 0 < cost <= launch40.budget(trial):
        raise ValueError("短试费用越界")
    launch40.verify_archive(folder / "town-source.zip", trial)
    with menu41.menu_rules():
        proof = proof40.verify(folder, trial)
        proof["choicesByModel"] = report44.summarize(folder, trial)
    counted = sum(
        group["请求"]
        for groups in proof["choicesByModel"].values()
        for group in groups.values()
    )
    if counted != calls:
        raise ValueError("各题型的请求合计与账本不符")
    if not proof["ok"] or proof["calls"] != calls or proof["cost"] != cost:
        raise ValueError("独立回放与账本不符")
    proof["database"] = launch40.database_hash(folder)
    # Persist the same JSON form used when checking a later registration.
    return json.loads(json.dumps(proof))


def registration(spec):
    trial = trial_spec(spec)
    with launch21.exclusive(TRIAL):
        proof = verification(TRIAL, trial)
        if launch29.read(TRIAL / "verified.json") != proof:
            raise ValueError("短试复核文件与重放不一致")
    registered = dict(
        spec, validatedBy=TRIAL.name, validation44=policy.fingerprint(proof),
        previousSpend={**spec["previousSpend"], TRIAL.name: proof["cost"]},
    )
    launch40.budget(registered)
    return registered


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    for action in ("offline", "stress", "validate-live", "verify", "register", "start-formal"):
        mode.add_argument("--" + action, action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec = candidate(plan)
    if args.stress:
        with ProcessPoolExecutor(max_workers=6) as pool:
            futures = [
                pool.submit(launch43.stress, seed, revised=True, settings=SETTINGS)
                for seed in (210801, 210802, 210803, 210804)
            ]
            futures.extend(
                pool.submit(launch43.stress, seed, revised=False)
                for seed in launch21.STAGES["formal"][0]
            )
            for future in futures:
                print(json.dumps(future.result(), ensure_ascii=False), flush=True)
        return
    if args.offline:
        from . import offline44

        for seed in launch21.STAGES["formal"][0]:
            print(json.dumps(offline44.check(plan, spec, seed), ensure_ascii=False))
        return
    if args.validate_live or args.register:
        if REGISTRATION.exists() or FOLDER.exists():
            raise ValueError("已有正式登记或目录")
    if args.validate_live:
        dispatch(plan, trial_spec(spec), TRIAL)
    if args.validate_live or args.verify:
        with launch21.exclusive(TRIAL):
            proof = verification(TRIAL, trial_spec(spec))
            path = TRIAL / "verified.json"
            if path.exists():
                if launch29.read(path) != proof:
                    raise ValueError("已有核验记录与本次复核不同")
            else:
                with path.open("x", encoding="utf8") as stream:
                    json.dump(proof, stream, ensure_ascii=False, indent=2)
        print("已核验", proof["calls"], proof["cost"])
    elif args.register:
        registered = registration(spec)
        with REGISTRATION.open("x", encoding="utf8") as stream:
            json.dump(registered, stream, ensure_ascii=False, indent=2)
        print("已登记", policy.fingerprint(registered))
    elif args.start_formal:
        frozen = launch29.read(REGISTRATION)
        if frozen != registration(spec):
            raise ValueError("正式登记、源码或对照发生变化")
        dispatch(plan, frozen, FOLDER)
    else:
        print("0.44 候选", policy.fingerprint(spec), "短试前余额", launch40.budget(spec))
        print("本次短试可用", remaining_trial_budget(spec), "已登记", REGISTRATION.exists(), "未发起请求")


if __name__ == "__main__":
    main()
