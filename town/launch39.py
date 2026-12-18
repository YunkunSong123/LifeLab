"""Separate the frozen 0.32 control, a three-day invitation trial and 0.33."""

import argparse
import hashlib
import json
import sqlite3
import zipfile
from contextlib import closing

from . import (
    admit21,
    launch21,
    launch28,
    launch29,
    launch30,
    launch38,
    policy,
    reply39,
    routes16,
    session33,
)

ROOT = launch21.ROOT
FOLDER = ROOT / "runs/formal33"
TRIAL = ROOT / "runs/probe39"
RETRY = ROOT / "runs/probe39b"
REGISTRATION = ROOT / "plan/formal33.json"
SETTINGS = {**launch38.SETTINGS, "invite39": True}
TRIAL_DAYS = 3
TRIAL_CAP = 3
CONTROL = "d1b3e8eed9f78454f42320f408f08e4fae4edf10f0341ff54294aee455456715"
CONTROL_DATABASE = "55fbf19dadbf87df1b90938262f0bec066f1ff0edb6d93168297ab9f488df05e"
EDITABLE = {
    "society",
    "clockwork",
    "social30",
    "feedback20",
    "feedback30",
    "simple38",
    "choice31",
    "decision31",
    "identity32",
    "audit30",
    "guard38",
    "session33",
    "menu32",
    "launch28",
    "confirm33",
    "launch38",
    "proof38",
}
NEW_SOURCES = (
    "launch39",
    "proof39",
    "invite39",
    "reply39",
    "contact39",
    "mail35",
    "settle35",
    "traffic37",
    "replay35",
    "observer",
)
ledger = launch38.ledger


def database_hash(folder):
    # A file digest is only meaningful once the writer has checkpointed its WAL.
    wal = folder / "study.sqlite-wal"
    if wal.exists() and wal.stat().st_size:
        raise ValueError("冻结账本仍有未合并的日志 " + folder.name)
    with (folder / "study.sqlite").open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def control():
    folder = launch38.FOLDER
    previous = launch29.read(launch38.REGISTRATION)
    if (
        not (folder / "PAUSE").is_file()
        or policy.fingerprint(previous) != CONTROL
        or database_hash(folder) != CONTROL_DATABASE
    ):
        raise ValueError("0.32 对照组未暂停或已变更")
    with zipfile.ZipFile(folder / "town-source.zip") as archive:
        for key, digest in previous["source"].items():
            name = "launch21" if key == "runner" else key
            raw = archive.read(f"town/{name}.py")
            if (
                hashlib.sha256(raw).hexdigest() != digest
                and policy.fingerprint(raw.decode("utf8").replace("\r\n", "\n"))
                != digest
            ):
                raise ValueError("0.32 封存源码不符 " + key)
    calls, cost = ledger(folder, previous, {1: 28, 2: 0})
    if (calls, cost) != (11421, 7.23872628):
        raise ValueError("0.32 回执或费用与封存结果不符")
    return previous, cost


def first_trial_cost(previous):
    """A failed attempt can include receipts after its last settled day."""
    spec = launch29.read(TRIAL / "manifest.json")
    if (
        not (TRIAL / "PAUSE").is_file()
        or spec["stage"] != TRIAL.name
        or spec["predecessor"] != CONTROL
        or spec["previousSpend"] != previous
        or spec["cap"] != TRIAL_CAP
    ):
        raise ValueError("第一次短试未暂停或历史费用不符")
    # PAUSE takes effect at a day boundary. A live writer may still have a
    # whole afternoon of billed calls left even if none is pending right now.
    with launch21.exclusive(TRIAL):
        path = TRIAL / "study.sqlite"
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            days = dict(db.execute("SELECT id,max(day) FROM frames GROUP BY id"))
        _, cost = ledger(TRIAL, spec, days)
    if not 0 < cost <= TRIAL_CAP:
        raise ValueError("第一次短试金额超出范围")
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
            raise ValueError("非社交条件变更 " + key)
    if SETTINGS != {**spec["settings"], "invite39": True}:
        raise ValueError("0.33 只允许增加邀约设置")

    # Preserve the raw-byte and text hashing conventions of the registered files.
    source = current["source"]
    for name in ("guard38", "simple38", "launch38", "proof38", *NEW_SOURCES):
        source[name] = policy.fingerprint((ROOT / f"town/{name}.py").read_text("utf8"))
    for key, old in spec["source"].items():
        if key not in EDITABLE and old != source[key]:
            raise ValueError("未经登记的对照源码变化 " + key)

    previous = {**spec["previousSpend"], "formal32": cost}
    if folder == RETRY:
        previous[TRIAL.name] = first_trial_cost(previous)
    spec.update(
        stage=FOLDER.name,
        predecessor=CONTROL,
        source=source,
        settings=SETTINGS,
        previousSpend=previous,
    )
    spec["decisionProtocol"].update(
        social="invite39",
        invitations={
            "actions": ["meet", "friend", "date"],
            "replyOptions": list(reply39.RESPONSES),
            "replyPageSize": reply39.PAGE_SIZE,
            "replyBeforeActiveChoice": True,
            "responseDaysAfterIssue": 2,
            "scheduleThroughDaysAfterAcceptance": 1,
            "oneEncounterPerPersonPerDay": True,
            "sameGroupSameActionMutualCanSettleImmediately": True,
            "replyConsumesActiveChoice": False,
            "explicitMutualConsent": True,
            "cancelOnElimination": True,
        },
    )
    spec["decisionProtocol"]["formatIsolation"]["stages"].append("social/reply")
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
        raise ValueError("邀约短试验证或费用不符")
    spec["previousSpend"][folder.name] = cost
    spec.update(validatedBy=folder.name, validation39=policy.fingerprint(proof))
    return spec


def budget(spec):
    remaining = round(launch30.TOTAL - sum(spec["previousSpend"].values()), 10)
    limit = spec.get("cap", remaining)
    if spec["combinedLimit"] != launch30.TOTAL or not 0 < limit <= remaining:
        raise ValueError("累计预算不足")
    return limit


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
            raise ValueError("0.33 已登记或已进入正式阶段")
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
        print("0.33 已登记", policy.fingerprint(spec))
        return
    else:
        frozen = launch29.read(REGISTRATION)
        trial = RETRY if frozen["validatedBy"] == RETRY.name else TRIAL
        spec = registration(plan, trial)
        if spec != frozen:
            raise ValueError("0.33 正式登记不符")
        folder = FOLDER
    limit = budget(spec)
    print(spec["stage"], "累计上限", launch30.TOTAL, "本轮上限", limit, flush=True)
    if not args.start_formal and not args.validate_live:
        return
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
            if args.validate_live:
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


if __name__ == "__main__":
    main()
