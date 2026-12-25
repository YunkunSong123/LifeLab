"""Fresh 0.31 worlds. No paid dispatch without a frozen registration and explicit start."""

import argparse
import hashlib
import json
import sqlite3
import zipfile
from contextlib import closing

from . import (
    admit21,
    audit30,
    confirm33,
    crisis29,
    dialogue37,
    launch21,
    launch28,
    launch29,
    limited34,
    policy,
    routes16,
    scope34,
    session33,
)

ROOT = launch21.ROOT
FOLDER = ROOT / "runs/formal31"
REGISTRATION = ROOT / "plan/formal31.json"
TOTAL = 800
SETTINGS = {**crisis29.SETTINGS, "social30": True, "dialogue37": True}


def specification(plan):
    spec = launch29.specification(plan)
    retired = launch29.retired37()
    prior = launch29.read(ROOT / "plan/formal30c.json")
    if (
        retired["stages"]["formal30c"]["manifest"] != policy.fingerprint(prior)
        or retired["previousSpend"]
        != {
            **prior["previousSpend"],
            "formal30c": retired["stages"]["formal30c"]["cost"],
        }
        or any(
            prior[k] != spec[k]
            for k in (
                "assignments",
                "models",
                "days",
                "endpoints",
                "exchange",
                "defaults",
            )
        )
    ):
        raise ValueError("旧费用、居民分配或模型条件不符")
    spec["previousSpend"] = dict(retired["previousSpend"])
    spec["retiredAudit"] = policy.fingerprint(retired)
    spec.pop("socialAmendment")
    spec.update(
        stage="formal31",
        combinedLimit=TOTAL,
        settings=SETTINGS,
        decisionProtocol={
            "social": "neutral32",
            "verifyOriginalPeer": True,
            "allowExplicitCancelFalseWithValidTarget": True,
            "targetRetryFromAttempt": 3,
            "actionRetryFromAttempt": 3,
            "allowExactDisplayedActionLine": True,
            "exactIntegerWorkAndMarketCodes": True,
            "rejectProjectRefundClaims": True,
            "rejectCopiedMenuPreamble": True,
            "checkReplyRecipientAndRole": True,
            "resourceBase": "living local population including children",
            "restoreCancelledNightSleep": True,
            "workPreviewIncludesAdjustedHours": True,
            "actionFirst": True,
            "targetIfRequired": True,
            "maxAnswersPerPhase": launch28.MAX_ANSWERS,
            "extraIntentOnlyAfterExhaustion": limited34.EXTRA_INTENT_ATTEMPTS,
            "intentReselectFromAttempt": 2,
            "formatIsolation": {
                "stages": ["social/action", "social/target", "intent", "confirmation"],
                "onlyTextReceipts": True,
                "outcome": confirm33.TECHNICAL,
                "stopAtModelMissedWindows": audit30.MODEL_LIMIT,
                "rollingDaysPerWorld": audit30.RATE_DAYS,
                "stopAtDailyMissedWindows": audit30.DAILY_LIMIT,
            },
            "checkPlaceholderAndProjectCode": True,
            "confirmation": {
                "renderer": "limited34",
                "checkAuthoredRole": scope34.REQUIRED,
                "roleMismatch": "stop this transaction and attachment, no substitution",
                "structuredResponseLimit": routes16.DIRECT_LIMIT,
                "inputReserve": routes16.SOCIAL_INPUT,
                "displayPartiesAndDates": True,
                "social": sorted(confirm33.SOCIAL),
                "work": ["housing=购房", "asset=收购/出售/升级", "crew", "pool=合作"],
                "market": ["aid=亲友赠餐", "aid=公共售餐"],
                "onInvalid": "retry same draft, isolate exhausted text formats only",
                "onlyExplicitConsent": True,
                "explicitDenialWithdraws": True,
            },
        },
        correspondence={
            "repeatDays": dialogue37.WINDOW,
            "oneActiveProjectPerPairAndType": True,
            "hideSentBody": True,
            "oneRepeatCorrection": True,
            "wordLimit": None,
            "maxTokens": None,
            "inputReserve": routes16.SOCIAL_INPUT,
            "outputReserve": routes16.SOCIAL_RESERVE,
        },
    )
    for name in (
        "social30",
        "firm35",
        "launch30",
        "dialogue37",
        "feedback30",
        "audit30",
        "forms30",
        "decision31",
        "choice31",
        "plain31",
        "menu32",
        "neutral32",
        "identity32",
        "label32",
        "confirm33",
        "consent33",
        "verify33",
        "terms33",
        "session33",
        "scope34",
        "limited34",
        "direction34",
        "roles34",
    ):
        spec["source"][name] = policy.fingerprint(
            (ROOT / "town" / (name + ".py")).read_text("utf8")
        )
    return spec


def archived_sources():
    """Verify the retired branch against its own archive, never the new runner."""
    if not (FOLDER / "PAUSE").is_file():
        raise ValueError("原版未封存")
    parent = launch29.read(REGISTRATION)
    if (
        policy.fingerprint(parent)
        != "858dba7ba344844785590c29e3f358dbe1b90ba41575a2a27837b55eb083a562"
    ):
        raise ValueError("原版登记与封存指纹不同")
    with zipfile.ZipFile(FOLDER / "town-source.zip") as archive:
        for key, digest in parent["source"].items():
            name = "launch21" if key == "runner" else key
            raw = archive.read(f"town/{name}.py")
            if (
                hashlib.sha256(raw).hexdigest() != digest
                and policy.fingerprint(raw.decode("utf8").replace("\r\n", "\n"))
                != digest
            ):
                raise ValueError("原版归档源码不符 " + key)
    return parent["source"]


def check(plan, *, archived=False):
    spec = specification(plan)
    if archived:
        spec["source"] = archived_sources()
    trial = ROOT / "runs/probe37"
    receipt = launch29.read(ROOT / "plan/probe37-costs.json")
    trial_spec = launch29.read(trial / "manifest.json")
    # Only the launcher gained a second, independently metered diagnostic after
    # the three-day check. Compare every world and prompt source with that run.
    tested = launch29.read(trial / "candidate.json")
    if policy.fingerprint(tested) != trial_spec["candidate"] or tested["source"][
        "launch30"
    ] != policy.fingerprint((trial / "launch30.py").read_text("utf8")):
        raise ValueError("通信验证存档不符")
    tested["source"]["launch30"] = spec["source"]["launch30"]
    if tested != spec:
        raise ValueError("待运行的实验与三日验证不符")
    with closing(
        sqlite3.connect((trial / "study.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        count, done, billed, cost = db.execute(
            "SELECT count(*),count(reply),count(fee),sum(fee) FROM calls"
        ).fetchone()
        if (
            trial_spec != json.loads(db.execute("SELECT spec FROM meta").fetchone()[0])
            or policy.fingerprint(trial_spec) != receipt["manifest"]
            or not count == done == billed == receipt["calls"]
            or round(cost, 10) != receipt["cost"]
            or not 0 < cost <= trial_spec["cap"] <= 4
            or dict(db.execute("SELECT id,max(day) FROM frames GROUP BY id")) != {1: 3}
        ):
            raise ValueError("通信验证未通过或费用不符")
    spec["previousSpend"]["probe37"] = receipt["cost"]
    spec["trial37"] = policy.fingerprint(receipt)
    spec["previousSpend"]["cue37"] = cue_cost()
    if spec != launch29.read(REGISTRATION) or not admit21.report()["通过"]:
        raise ValueError("0.31 协议或模型准入不符")
    limit = round(TOTAL - sum(spec["previousSpend"].values()), 10)
    if not 0 < limit <= TOTAL:
        raise ValueError("累计预算已用尽")
    return spec, limit


def cue_cost():
    folder = ROOT / "runs/cue37"
    manifest = launch29.read(folder / "manifest.json")
    result = launch29.read(folder / "summary.json")
    receipt = launch29.read(ROOT / "plan/cue37-costs.json")
    with closing(
        sqlite3.connect((folder / "study.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        n, done, billed, fee = db.execute(
            "SELECT count(*),count(reply),count(fee),sum(fee) FROM calls"
        ).fetchone()
        if (
            manifest != json.loads(db.execute("SELECT spec FROM meta").fetchone()[0])
            or policy.fingerprint(manifest) != receipt["manifest"]
            or result["manifest"] != receipt["manifest"]
            or len(result["rows"]) != manifest["n"]
            or not n == done == billed == receipt["calls"]
            or not result["cost"] == round(fee, 10) == receipt["cost"]
            or not 0 < fee <= manifest["cap"] <= 4
        ):
            raise ValueError("配对提示验证回执或费用不符")
    return receipt["cost"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-formal", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec, limit = check(
        plan, archived=not args.start_formal and (FOLDER / "PAUSE").exists()
    )
    print("0.31 累计上限", TOTAL, "本轮可用", limit)
    if not args.start_formal:
        return
    with launch21.exclusive(FOLDER):
        if (FOLDER / "PAUSE").exists():
            raise ValueError("0.31 已手动暂停")
        manifest = FOLDER / "manifest.json"
        if manifest.exists() and launch29.read(manifest) != spec:
            raise ValueError("已有 0.31 实验登记不同")
        keys = routes16.credentials({route["service"] for route in plan["models"]})

        def submit(route, body):
            return routes16.submit(route, body, keys[route["service"]])

        if not manifest.exists():
            manifest.write_bytes(REGISTRATION.read_bytes())
        # The short authorization replies still read the complete social draft.
        # Preserve the existing social input allowance on the direct route.
        runtime_plan = dict(
            plan,
            models=[
                dict(route, input_reserve=routes16.SOCIAL_INPUT)
                for route in plan["models"]
            ],
        )
        launch28.run(
            runtime_plan,
            spec,
            limit,
            submit,
            folder=FOLDER,
            session_type=session33.ContinuingSession,
            settings=SETTINGS,
        )


if __name__ == "__main__":
    main()
