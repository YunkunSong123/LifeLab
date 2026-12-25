"""Fresh, single-world B study. Paid dispatch requires an explicit flag."""

import argparse
import hashlib
import json
import math
import tempfile
import zipfile
from contextlib import closing, contextmanager
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from . import (
    admit21,
    batch21,
    launch21,
    launch27,
    launch28,
    launch40,
    launch41,
    launch44,
    menu41,
    meter21,
    policy,
    routes16,
)
from .v45.offline import inline_answer
from .v49b import checks
from .v49c.limits import SCHEDULE
from .v49e import feather
from .v49f import transport
from .v49j import concurrency, glm, study

ROOT = launch21.ROOT
FOLDER = ROOT / "runs/world1_49l"
SEED = 210801
LLAMA = "meta-llama/llama-3.1-8b-instruct"
OUTPUT = 16384


def registration(budget_cny=0.0, days=1080):
    spec = json.loads((ROOT / "plan/settings.json").read_bytes())
    if not math.isfinite(budget_cny) or budget_cny < 0:
        raise ValueError("预算必须是非负有限数")
    if not 1 <= days <= spec["days"]:
        raise ValueError("实验天数超出登记范围")
    spec["days"] = days
    spec["budgetCNY"] = {"limit": budget_cny, "alreadyCommitted": 0}
    if spec["settings"] != launch44.SETTINGS or spec["worldSeeds"][0] != SEED:
        raise ValueError("世界一设置不符")
    seed = str(SEED)
    spec.update(
        stage=FOLDER.name,
        worldSeeds=[SEED],
        combinedLimit=budget_cny,
        previousSpend={},
        assignments={seed: batch21.AgentSession(100, SEED, plan=spec).routes},
        continuation49e={"closedDays": {seed: -1}, "legacyWindows": []},
        continuation49f={"firstDay": {seed: 0}},
        continuation49g={"firstDay": {seed: 0}},
        continuation49j={"closedDays": {seed: -1}},
        transport49c=deepcopy(SCHEDULE),
        parallel49h={},
        llamaOutputTokens=OUTPUT,
        glmWire=glm.WIRE,
        source={
            p.relative_to(ROOT / "town").with_suffix("").as_posix(): hashlib.sha256(
                p.read_bytes()
            ).hexdigest()
            for p in sorted((ROOT / "town").rglob("*.py"))
        },
    )
    concurrency.configure(spec)
    return spec


def remaining(spec):
    return spec["combinedLimit"] - sum(spec["previousSpend"].values())


@contextmanager
def llama_output(spec):
    base_payload = routes16.payload
    base_send = routes16.submit
    expected = next(r for r in spec["models"] if r["model"] == LLAMA)
    approved = dict(expected, input_reserve=routes16.SOCIAL_INPUT)

    def build(route, messages):
        body = base_payload(route, messages)
        if route["model"] == LLAMA:
            body["max_tokens"] = spec["llamaOutputTokens"]
        return body

    def send(route, body, key):
        if route["model"] != LLAMA:
            return base_send(route, body, key)
        if (
            route != approved
            or route["provider"] != "deepinfra/fp8"
            or not body.get("messages")
            or body != build(route, body["messages"])
        ):
            raise ValueError("Llama 请求与登记不符")
        call = transport.post(route, body, key)
        call["llamaOutputTokens"] = body["max_tokens"]
        return call

    with (
        patch.object(routes16, "payload", build),
        patch.object(routes16, "submit", send),
    ):
        yield


def run(folder, spec, days, simulator=None):
    plan = dict(
        spec,
        exchange_assumption=spec["exchange"],
        models=[dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in spec["models"]],
    )
    with (
        study.runtime(spec, folder),
        patch.object(launch27, "ThreadPoolExecutor", launch28.ThreadPoolExecutor),
        feather.endpoint(),
        llama_output(spec),
        patch.object(admit21, "plan21", return_value=plan),
        menu41.menu_rules(),
        patch.dict(launch21.STAGES, {"formal": ([SEED], days)}),
    ):
        if simulator is None:
            keys = routes16.credentials({"Featherless", "OpenRouter"})

            def submit(route, body):
                return routes16.submit(route, body, keys[route["service"]])
        else:
            submit = simulator
        launch28.run(
            plan,
            spec,
            remaining(spec) if simulator is None else 1000,
            submit,
            folder=folder,
            session_type=menu41.MenuSession,
            settings=spec["settings"],
            offline=simulator is not None,
        )


def simulate(route, body):
    if body.get("max_tokens") != (OUTPUT if route["model"] == LLAMA else None):
        raise ValueError("输出额度不符")
    text = body["messages"][1]["content"]
    if text.startswith("{") and '"本人账本":' in text and '"今晚用餐":' not in text:
        answer = inline_answer(json.loads(text))
        sample = launch41.offline_reply(route, {"messages": [{}, {"content": ""}]})
        call = dict(sample, raw=policy.encode(answer))
    else:
        call = checks.simulate(route, body)
    if route["service"] == feather.SERVICE:
        call["cost"] = routes16.estimate(route, 1, call["input"], call["output"])
    if glm.active(route):
        call["wireModel49j"] = glm.WIRE
    return call


def rehearse(spec):
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        run(folder, spec, 1, simulate)
        journal = meter21.Journal(folder / "study.sqlite", spec)
        with closing(journal.db):
            if journal.latest(1)["day"] != 1 or journal.latest(2) is not None:
                raise ValueError("首日演练失败")
            count = journal.db.execute("SELECT count(*) FROM calls").fetchone()[0]
            print("离线首日回执", count, flush=True)


def seal(spec):
    manifest = FOLDER / "manifest.json"
    archive = FOLDER / "town-source.zip"
    if not manifest.exists():
        if (FOLDER / "study.sqlite").exists():
            raise ValueError("已有账本缺失登记")
        with manifest.open("x", encoding="utf8") as stream:
            json.dump(spec, stream, ensure_ascii=False, indent=2)
    if json.loads(manifest.read_bytes()) != spec:
        raise ValueError("登记发生变化")
    if not archive.exists():
        with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED) as bundle:
            for name in spec["source"]:
                path = f"town/{name}.py"
                bundle.write(ROOT / path, path)
            bundle.write(manifest, "manifest.json")
    launch40.verify_archive(archive, spec)


def export_metrics():
    import csv
    import sqlite3

    path = (FOLDER / "study.sqlite").resolve().as_uri()
    with closing(sqlite3.connect(path + "?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT stats FROM frames WHERE id=1 ORDER BY day")
        first = rows.fetchone()
        if first is None:
            raise ValueError("尚无可导出的检查点")
        stats = json.loads(first[0])
        target = FOLDER / "metrics.csv"
        with target.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=stats)
            writer.writeheader()
            writer.writerow(stats)
            writer.writerows(json.loads(row[0]) for row in rows)
    print(target)


def main():
    args = argparse.ArgumentParser()
    mode = args.add_mutually_exclusive_group()
    mode.add_argument("--start-world1", action="store_true", help="使用真实 API，可能产生费用")
    mode.add_argument("--export", action="store_true", help="导出已保存的逐日指标，不调用 API")
    args.add_argument("--budget-cny", type=float, default=0, help="本次实验累计估算上限（元）")
    args.add_argument("--days", type=int, default=1080, help="目标总天数，1 到 1080")
    options = args.parse_args()
    if options.export:
        export_metrics()
        return
    paid = options.start_world1
    if paid and not (math.isfinite(options.budget_cny) and options.budget_cny > 0):
        args.error("正式实验必须显式指定正数 --budget-cny")
    if not paid and options.budget_cny:
        args.error("离线演练不需要预算")
    spec = registration(options.budget_cny, options.days)
    rehearse(spec)
    if not paid:
        return
    with launch21.exclusive(FOLDER):
        if (FOLDER / "PAUSE").exists() or (FOLDER / "summary.json").exists():
            raise ValueError("已暂停或完成")
        with feather.endpoint():
            routes16.credentials({"Featherless", "OpenRouter"})
        feather.catalog()
        glm.catalog()
        token = feather.key()
        feather.account(token)
        meta = feather.metadata(feather.PLAN_PATH, token)
        units = feather.metadata(feather.MODEL_PATH)["concurrency_cost"]
        if (
            meta["concurrency"] < 20 * (units + 1)
            or (meta.get("max_model_size") or 9) < 9
        ):
            raise ValueError("Featherless 容量不足")
        seal(spec)
        run(FOLDER, spec, spec["days"])


if __name__ == "__main__":
    main()
