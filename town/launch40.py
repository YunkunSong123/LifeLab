"""Register the daily choices trial and two new 0.34 towns, with one shared cap."""

import argparse
import hashlib
import json
import sqlite3
import zipfile
from contextlib import closing

from . import (
    admit21,
    daily40,
    launch21,
    launch28,
    launch29,
    launch30,
    launch39,
    policy,
    routes16,
    session33,
)

ROOT = launch21.ROOT
FOLDER = ROOT / "runs/formal34"
TRIAL = ROOT / "runs/probe40"
RETRY = ROOT / "runs/probe40b"
REGISTRATION = ROOT / "plan/formal34.json"
SETTINGS = {**launch39.SETTINGS, "daily40": True}
TRIAL_DAYS = 3
TRIAL_CAP = 3
CONTROL = "5853e2e10602b52734e85d8b906591eeabaffd29e167e1d3c9a826752d469557"
CONTROL_DATABASE = "ca597757e269fd49f9f193bec3034450e6ab1aead01175541eb395d3e101e93e"
EDITABLE = {
    "structure",
    "clockwork",
    "industry",
    "society",
    "cognition17",
    "feedback30",
    "format22",
    "launch28",
    "proof38",
    "audit30",
    "guard38",
    "contact39",
    "shocks",
}
NEW_SOURCES = ("daily40", "proof40", "launch40")
ledger = launch39.ledger
database_hash = launch39.database_hash
budget = launch39.budget


def verify_archive(path, spec):
    # Early modules were registered as raw bytes, later ones as normalized text.
    with zipfile.ZipFile(path) as archive:
        for key, digest in spec["source"].items():
            name = "launch21" if key == "runner" else key
            raw = archive.read(f"town/{name}.py")
            if (
                hashlib.sha256(raw).hexdigest() != digest
                and policy.fingerprint(raw.decode("utf8").replace("\r\n", "\n"))
                != digest
            ):
                raise ValueError("封存源码不符 " + key)


def archive_sources(folder, spec):
    path = folder / "town-source.zip"
    if not path.exists():
        files = sorted((ROOT / "town").glob("*.py"))
        files.extend(
            [
                ROOT / "town/monitor22.html",
                ROOT / "protocol34.md",
                launch39.REGISTRATION,
            ]
        )
        if folder == FOLDER:
            files.extend(
                [REGISTRATION, ROOT / "runs" / spec["validatedBy"] / "verified.json"]
            )
        temporary = path.with_suffix(".tmp")
        with zipfile.ZipFile(
            temporary, "w", compression=zipfile.ZIP_DEFLATED
        ) as archive:
            for file in files:
                if file.is_file():
                    archive.write(file, file.relative_to(ROOT).as_posix())
            archive.write(folder / "manifest.json", f"runs/{folder.name}/manifest.json")
        verify_archive(temporary, spec)
        temporary.replace(path)
    else:
        verify_archive(path, spec)


def control():
    folder = launch39.FOLDER
    spec = launch29.read(launch39.REGISTRATION)
    if (
        not (folder / "PAUSE").is_file()
        or policy.fingerprint(spec) != CONTROL
        or database_hash(folder) != CONTROL_DATABASE
    ):
        raise ValueError("0.33 对照未暂停或封存已变更")
    verify_archive(folder / "town-source.zip", spec)
    # Day 80 had 237 receipts before the pause. Include their fees even though
    # the last settled state is day 79. No day-80 decisions enter either town.
    calls, cost = ledger(folder, spec, {1: 79, 2: 0})
    if (calls, cost) != (32465, 22.06684008):
        raise ValueError("0.33 已返回请求或费用不符")
    return spec, cost


def first_trial_cost(previous):
    manifest = launch29.read(TRIAL / "manifest.json")
    if (
        not (TRIAL / "PAUSE").is_file()
        or manifest["stage"] != TRIAL.name
        or manifest["predecessor"] != CONTROL
        or manifest["previousSpend"] != previous
        or manifest["cap"] != TRIAL_CAP
    ):
        raise ValueError("第一次短试未暂停或历史费用不符")
    with launch21.exclusive(TRIAL):
        path = TRIAL / "study.sqlite"
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            days = dict(db.execute("SELECT id,max(day) FROM frames GROUP BY id"))
        _, cost = ledger(TRIAL, manifest, days)
    if not 0 < cost <= TRIAL_CAP:
        raise ValueError("第一次短试超出经费范围")
    return cost


def candidate(plan, folder=TRIAL):
    if folder not in (TRIAL, RETRY):
        raise ValueError("验证目录未登记")
    spec, cost = control()
    current = launch30.specification(plan)
    for key, value in current.items():
        if (
            key
            not in {
                "stage",
                "source",
                "settings",
                "previousSpend",
                "decisionProtocol",
                "correspondence",
            }
            and value != spec[key]
        ):
            raise ValueError("实验条件与对照不符 " + key)
    if SETTINGS != {**spec["settings"], "daily40": True}:
        raise ValueError("0.34 只允许增加 daily40 设置")
    source = current["source"]
    for name in (
        "guard38",
        "simple38",
        "launch38",
        "proof38",
        *launch39.NEW_SOURCES,
        *NEW_SOURCES,
    ):
        source[name] = policy.fingerprint((ROOT / f"town/{name}.py").read_text("utf8"))
    if set(source) != set(spec["source"]) | set(NEW_SOURCES):
        raise ValueError("源码清单与登记范围不符")
    for key, old in spec["source"].items():
        if key not in EDITABLE and old != source[key]:
            raise ValueError("未经登记的源码变化 " + key)

    previous = {**spec["previousSpend"], launch39.FOLDER.name: cost}
    if folder == RETRY:
        previous[TRIAL.name] = first_trial_cost(previous)
    spec.pop("validatedBy")
    spec.update(
        stage=FOLDER.name,
        predecessor=CONTROL,
        source=source,
        settings=SETTINGS,
        previousSpend=previous,
    )
    spec["decisionProtocol"]["daily40"] = {
        "returnToWork": {
            "classes": 3,
            "minutesPerClass": 120,
            "normalWorkChoicesFromNextMorning": True,
            "requireAggregateVacancyForSelfEmployment": False,
        },
        "leisure": {
            "field": "leisure",
            "options": list(daily40.OPTIONS),
            "explicitDecline": daily40.DECLINE,
            "window": "work or market if no work choice",
            "choicesPerDay": 1,
            "sameDayFreeMinutes": [30, 60],
            "omissionCountsAsChoice": False,
        },
        "performance": {
            "price": 5,
            "start": 1200,
            "duration": 60,
            "impulseOnCompletion": 8,
        },
    }
    return spec


def trial_spec(spec, folder=TRIAL):
    if folder not in (TRIAL, RETRY):
        raise ValueError("验证目录未登记")
    return {
        **spec,
        "stage": folder.name,
        "candidate": policy.fingerprint(spec),
        "seed": launch21.STAGES["formal"][0][0],
        "cap": TRIAL_CAP,
        "days": TRIAL_DAYS,
        "start": 0,
        "end": TRIAL_DAYS,
    }


def registration(plan, folder=TRIAL):
    if folder == TRIAL and (RETRY / "manifest.json").exists():
        raise ValueError("已有第二次短试，不可省略其费用")
    spec = candidate(plan, folder)
    trial = trial_spec(spec, folder)
    calls, cost = ledger(folder, trial, {1: TRIAL_DAYS})
    proof = launch29.read(folder / "verified.json")
    if (
        not 0 < cost <= TRIAL_CAP
        or proof["ok"] is not True
        or proof["calls"] != calls
        or proof["cost"] != cost
        or proof["manifest"] != policy.fingerprint(trial)
        or proof["database"] != database_hash(folder)
    ):
        raise ValueError("转岗和休闲短试验证或费用不符")
    verify_archive(folder / "town-source.zip", trial)
    spec["previousSpend"][folder.name] = cost
    spec.update(validatedBy=folder.name, validation40=policy.fingerprint(proof))
    return spec


def dispatch(plan, spec, folder, limit, *, trial):
    with launch21.exclusive(folder):
        if (folder / "PAUSE").exists():
            raise ValueError("已暂停")
        manifest = folder / "manifest.json"
        if manifest.exists():
            if launch29.read(manifest) != spec:
                raise ValueError("登记变化，不可接写")
        else:
            with manifest.open("x", encoding="utf8") as stream:
                json.dump(spec, stream, ensure_ascii=False, indent=2)
        archive_sources(folder, spec)
        keys = routes16.credentials({r["service"] for r in plan["models"]})

        def submit(route, body):
            return routes16.submit(route, body, keys[route["service"]])

        runtime = dict(
            plan,
            models=[
                dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]
            ],
        )
        original = launch21.STAGES["formal"]
        try:
            if trial:
                launch21.STAGES["formal"] = ([spec["seed"]], TRIAL_DAYS)
            launch28.run(
                runtime,
                spec,
                limit,
                submit,
                folder=folder,
                session_type=session33.ContinuingSession,
                settings=SETTINGS,
            )
        finally:
            launch21.STAGES["formal"] = original


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--validate-live", action="store_true")
    mode.add_argument("--register", action="store_true")
    mode.add_argument("--start-formal", action="store_true")
    parser.add_argument("--retry-trial", action="store_true")
    args = parser.parse_args()
    if args.retry_trial and not (args.validate_live or args.register):
        parser.error("--retry-trial 仅用于验证或登记")
    plan = admit21.plan21()
    trial = RETRY if args.retry_trial else TRIAL
    if args.validate_live or args.register:
        if REGISTRATION.exists() or FOLDER.exists():
            raise ValueError("0.34 已登记或已进入正式阶段")
        if trial == TRIAL and (RETRY / "manifest.json").exists():
            raise ValueError("已有第二次短试，请核对登记")
    if args.validate_live:
        if (trial / "verified.json").exists() or (trial / "summary.json").exists():
            raise ValueError("验证已结束，不可重复启动")
        folder = trial
        spec = trial_spec(candidate(plan, trial), trial)
    elif args.register:
        spec = registration(plan, trial)
        budget(spec)
        with REGISTRATION.open("x", encoding="utf8") as stream:
            json.dump(spec, stream, ensure_ascii=False, indent=2)
        print("0.34 已登记", policy.fingerprint(spec))
        return
    elif not args.start_formal and not REGISTRATION.exists():
        spec = candidate(plan)
        print("0.34 未登记，短试前额度", budget(spec), "单次短试上限", TRIAL_CAP)
        return
    else:
        frozen = launch29.read(REGISTRATION)
        trial = RETRY if frozen["validatedBy"] == RETRY.name else TRIAL
        spec = registration(plan, trial)
        if spec != frozen:
            raise ValueError("0.34 正式登记不符")
        folder = FOLDER
    limit = budget(spec)
    print(spec["stage"], "累计上限", launch30.TOTAL, "本轮上限", limit, flush=True)
    if args.start_formal or args.validate_live:
        dispatch(plan, spec, folder, limit, trial=args.validate_live)


if __name__ == "__main__":
    main()
