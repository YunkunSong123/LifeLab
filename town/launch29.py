"""Fresh formal 0.29 towns. Previous paid runs only contribute to accounting."""

import argparse
import json
import sqlite3
from contextlib import closing

from . import admit21, crisis29, launch21, launch28, policy, routes16, shocks

ROOT = launch21.ROOT
FOLDER = ROOT / "runs/formal29"
REGISTRATION = ROOT / "plan/formal29.json"
TOTAL = 500
PRIOR = ("formal25", "formal26", "compare27", "formal27", "formal28")


def read(path):
    return json.loads(path.read_text("utf8"))


def retired37():
    ledger = read(ROOT / "plan/retired37.json")
    if (
        policy.fingerprint(ledger)
        != "b20c779e58490f48729d567ae256bf0b815ed6c018a5b18c76502a42de399a12"
    ):
        raise ValueError("历史费用凭证与封存前核验结果不符")
    return ledger


def previous():
    totals = {}
    for stage in PRIOR:
        folder = ROOT / "runs" / stage
        if stage == "compare27" and not folder.exists():
            receipt = retired37()["stages"][stage]
            if receipt["cost"] != read(REGISTRATION)["previousSpend"][stage]:
                raise ValueError("已清理的财政对照费用不符")
            totals[stage] = receipt["cost"]
            continue
        if stage != "compare27" and not folder.exists():
            retired = read(ROOT / "plan/retired-costs.json")
            receipt = retired[stage]
            if (
                policy.fingerprint(retired)
                != "f1c876fde285e0e9a43ff88f661636657233e1c22ed0f915e99445cdf5a6ec92"
                or receipt["registration"]
                != policy.fingerprint(read(ROOT / "plan" / (stage + ".json")))
                or receipt["fee"] != read(REGISTRATION)["previousSpend"][stage]
            ):
                raise ValueError(stage + " 历史费用凭证不符")
            totals[stage] = receipt["fee"]
            continue
        if stage != "compare27" and not (folder / "PAUSE").is_file():
            raise ValueError(stage + " 未暂停")
        uri = (folder / "study.sqlite").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            manifest = json.loads(db.execute("SELECT spec FROM meta").fetchone()[0])
            if manifest != read(folder / "manifest.json") or manifest["stage"] != stage:
                raise ValueError(stage + " 登记与数据库不符")
            count, receipts, charged, spent = db.execute(
                "SELECT count(*),count(reply),count(fee),sum(fee) FROM calls"
            ).fetchone()
            if not count or count != receipts or count != charged or not spent:
                raise ValueError(stage + " 费用或在途请求待核对")
            if stage == "compare27":
                proof = read(folder / "verified.json")
                days = dict(db.execute("SELECT id,max(day) FROM frames GROUP BY id"))
                if (
                    days != {1: 30, 2: 30}
                    or proof["requests"] != count
                    or policy.fingerprint(manifest) != proof["spec"]
                ):
                    raise ValueError("财政对照未完整结算")
            elif manifest != read(ROOT / "plan" / (stage + ".json")):
                raise ValueError(stage + " 旧协议不符")
            totals[stage] = round(spent, 10)
    return totals


def specification(plan):
    spec = launch28.specification(plan)
    prior = read(launch28.REGISTRATION)
    for key in ("models", "assignments", "defaults", "days", "exchange", "endpoints"):
        if spec[key] != prior[key]:
            raise ValueError("历史对照条件改变 " + key)
    spec.update(
        stage="formal29",
        settings=crisis29.SETTINGS,
        combinedLimit=TOTAL,
        previousSpend=previous(),
        trial=prior["trial"],
        majorEvents=sorted(shocks.MAJOR),
        sharedCooldown=shocks.COOLDOWN_DAYS,
    )
    from . import letters29

    spec["socialAmendment"] = dict(
        letters29.amendment(),
        wordLimit=letters29.WORD_LIMIT,
        maxTokens=letters29.SOCIAL_TOKENS,
    )
    for name in (
        "crisis29",
        "relief29",
        "launch29",
        "screen16",
        "admit21",
        "letters29",
    ):
        spec["source"][name] = policy.fingerprint(
            (ROOT / "town" / (name + ".py")).read_text("utf8")
        )
    return spec


def check(plan):
    spec = specification(plan)
    if spec != read(REGISTRATION) or not admit21.report()["通过"]:
        raise ValueError("协议或模型准入不符")
    if (FOLDER / "manifest.json").exists() and read(FOLDER / "manifest.json") != spec:
        raise ValueError("已有实验登记不同")
    limit = round(TOTAL - sum(spec["previousSpend"].values()), 10)
    if not 0 < limit <= TOTAL:
        raise ValueError("已达累计上限")
    return spec, limit


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-formal", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec, limit = check(plan)
    print("0.29 累计上限", TOTAL, "本轮上限", limit, flush=True)
    if not args.start_formal:
        return
    with launch21.exclusive(FOLDER):
        keys = routes16.credentials({route["service"] for route in plan["models"]})

        def submit(route, body):
            return routes16.submit(route, body, keys[route["service"]])

        manifest = FOLDER / "manifest.json"
        if not manifest.exists():
            manifest.write_bytes(REGISTRATION.read_bytes())
        launch28.run(
            plan,
            spec,
            limit,
            submit,
            folder=FOLDER,
            session_type=crisis29.Session,
            settings=crisis29.SETTINGS,
        )


if __name__ == "__main__":
    main()
