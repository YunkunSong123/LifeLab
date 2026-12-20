"""A fixed, resumable matched experiment. Only --live may send requests."""

import argparse
import hashlib
import json
import math
import random
import sqlite3
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from pathlib import Path

from .. import (
    admit21, launch21, launch29, launch40, launch44, meter21, policy,
    screen16, server, watch27,
)
from ..v45 import followup, probe
from . import scenarios, transport

FOLDER = launch44.ROOT / "runs" / "sensitivity46"
OUTPUT = launch44.ROOT / "output" / "sensitivity46"
CAP = 2.0
SHUFFLE = 460222
PREVIOUS = {
    probe.FOLDER: "89f17395db63540edd807466b0840207148b47f47cdf8e556477fbd36e42587e",
    followup.FOLDER: "0bdd53b9e743db1ad0f68d0b2acb053e6d949a99404e10b1d164f428c7445f41",
}


def previous_cost(plan):
    base = launch44.trial_spec(launch44.candidate(plan))
    if (policy.fingerprint(base) != probe.CONTROL
            or launch40.database_hash(launch44.TRIAL) != probe.DATABASE):
        raise ValueError("0.44 对照已变化")
    previous = base["previousSpend"].copy()
    _, previous[launch44.TRIAL.name] = launch40.ledger(launch44.TRIAL, base, {1: 3})
    for folder, digest in PREVIOUS.items():
        spec = launch29.read(folder / "manifest.json")
        proof = launch29.read(folder / "verified.json")
        if (spec["previousSpend"] != previous or proof["manifest"] != policy.fingerprint(spec)
                or proof["database"] != digest or launch40.database_hash(folder) != digest):
            raise ValueError("前次诊断已变化")
        uri = (folder / "study.sqlite").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            total, complete, fee = db.execute("SELECT count(*),count(reply),sum(fee) FROM calls").fetchone()
        if total != complete or total != proof["calls"] or round(fee, 10) != proof["cost"]:
            raise ValueError("前次费用或回执不全")
        previous[folder.name] = proof["cost"]
    return previous


def jobs(plan, items):
    queued = []
    for model in plan["models"]:
        modes = ("direct", "thinking") if model["model"] in transport.LIMITS else ("direct",)
        for mode in modes:
            route = transport.arm(model, mode)
            for item in items:
                key = f"{item.key}/{model['label'].split()[0]}/{mode}"
                body = transport.payload(route, item.form.messages)
                queued.append((key, route, item, policy.fingerprint(body)))
    random.Random(SHUFFLE).shuffle(queued)
    if len({key for key, *_ in queued}) != len(items) * 7:
        raise ValueError("分组或题数错误")
    return queued


def prepare(plan):
    previous = previous_cost(plan)
    items = scenarios.generate(plan)
    queue = jobs(plan, items)
    files = [Path(__file__).parent / name for name in (
        "__init__.py", "study.py", "scenarios.py", "transport.py",
    )]
    files += [Path(probe.__file__).parent / name for name in (
        "__init__.py", "choice.py", "layout.py", "probe.py", "followup.py",
    )]
    spec = {
        "stage": FOLDER.name, "seed": scenarios.SEED, "sample": scenarios.COUNT,
        "states": scenarios.STATES, "shuffle": SHUFFLE, "count": len(queue),
        "previousSpend": previous, "combinedLimit": 800, "cap": CAP, "base": probe.CONTROL,
        "models": plan["models"], "exchange": plan["exchange_assumption"],
        "sameArmLimits": transport.LIMITS, "qwenThinkingBudget": transport.THINKING_BUDGET,
        "questions": policy.fingerprint([(k, digest) for k, _, _, digest in queue]),
        "sources": {p.relative_to(launch44.ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in files},
        "measures": [
            "first-answer validity and observed thinking", "purchase and quantity by condition",
            "paired pantry, cash and hunger contrasts at fixed order",
            "market order flips and identical-question flips",
            "work and leisure independent reversals and identical-question flips",
            "cost, output tokens and elapsed time",
        ],
    }
    launch40.budget(spec)
    return json.loads(json.dumps(spec)), queue


def archive(spec):
    path = FOLDER / "manifest.json"
    if not path.exists():
        with path.open("x", encoding="utf8") as file:
            json.dump(spec, file, ensure_ascii=False, indent=2)
    if launch29.read(path) != spec:
        raise ValueError("已登记条件不同，不可接写")
    path = FOLDER / "source.zip"
    if not path.exists():
        with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as files:
            for name in spec["sources"]:
                files.write(launch44.ROOT / name, name)
            files.write(FOLDER / "manifest.json", "manifest.json")
    with zipfile.ZipFile(path) as files:
        if json.loads(files.read("manifest.json")) != spec:
            raise ValueError("存档清单变化")
        for name, digest in spec["sources"].items():
            if hashlib.sha256(files.read(name)).hexdigest() != digest:
                raise ValueError("存档源码变化")


def dispatch(plan, spec, queue):
    if (FOLDER / "PAUSE").exists() or (FOLDER / "verified.json").exists():
        raise ValueError("测试暂停或已完成")
    journal = meter21.Journal(FOLDER / "study.sqlite", spec)
    with closing(journal.db), transport.meter_payloads():
        meter = transport.Meter(journal, plan, launch40.budget(spec), transport.sender(plan))

        def send(job):
            key, route, item, _ = job
            if (FOLDER / "PAUSE").exists():
                meter.fail("已暂停")
            meter(key, route["model"], item.form.messages)

        # Before dispatching the rest, require visible evidence that both
        # treatment endpoints actually accepted the thinking parameter.
        first = []
        for model in transport.LIMITS:
            for mode in ("thinking", "direct"):
                first.append(next(job for job in queue if job[1]["model"] == model
                                  and job[0].endswith("/" + mode) and job[2].slot == "market"))
        for job in first:
            send(job)
            blob = journal.db.execute(
                "SELECT reply FROM calls WHERE k=? OR k LIKE ? ORDER BY started DESC LIMIT 1",
                (job[0], job[0] + "/net/%"),
            ).fetchone()[0]
            call = server.unpack(blob)
            print(job[1]["label"], job[0].split("/")[-1], call.get("thinking_observed"),
                  call.get("reasoning_tokens"), call.get("finish"), flush=True)
            if job[1]["thinking"] and not call.get("thinking_observed"):
                raise ValueError("预检未观察到推理，停止扩大请求")
        started = {job[0] for job in first}
        with ThreadPoolExecutor(max_workers=14) as pool:
            waiting = [pool.submit(send, job) for job in queue if job[0] not in started]
            try:
                for count, task in enumerate(as_completed(waiting), len(first) + 1):
                    task.result()
                    if count % 100 == 0:
                        print(count, "估算含预留", round(meter.spent, 6), flush=True)
            except BaseException:
                meter.stop.set()
                for task in waiting:
                    task.cancel()
                raise


def verify(plan, spec, queue):
    uri = (FOLDER / "study.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        if json.loads(db.execute("SELECT spec FROM meta").fetchone()[0]) != spec:
            raise ValueError("测试库与登记不符")
        if any(db.execute("SELECT 1 FROM " + table + " LIMIT 1").fetchone()
               for table in ("worlds", "frames", "decisions")):
            raise ValueError("诊断库不能包含世界")
        calls = {key: values for key, *values in db.execute(
            "SELECT k,model,digest,fee,reply,elapsed FROM calls"
        )}
    count = len(calls)
    results = []
    for key, route, item, digest in queue:
        cost = elapsed = 0
        retry = 0
        while True:
            attempt = key + f"/net/{retry}" if retry else key
            model, actual, fee, blob, seconds = calls.pop(attempt)
            if model != route["model"] or actual != digest or not blob:
                raise ValueError("模型、载荷或回执不符 " + attempt)
            call = server.unpack(blob)
            transport.audit(route, call)
            charge = screen16.charge(route, call, plan["exchange_assumption"], meter21.reserve)
            if not math.isclose(charge, fee, rel_tol=0, abs_tol=1e-12):
                raise ValueError("计费不符 " + attempt)
            cost += fee
            elapsed += seconds
            if not call.get("error"):
                break
            if call["error"] not in watch27.TRANSIENT:
                raise ValueError("非网络重试 " + attempt)
            retry += 1
        truncated = call["finish"] == "length"
        raw = None if truncated or call["refusal"] else call["raw"]
        results.append(dict(
            item.evaluate(raw), model=route["label"].split()[0], thinking=route["thinking"],
            observed=call["thinking_observed"], reasoning=call["reasoning_tokens"],
            input=call["input"], output=call["output"], truncated=truncated,
            cost=round(cost, 12), elapsed=round(elapsed, 4), retry=retry,
        ))
    fee = round(sum(x["cost"] for x in results), 10)
    if calls or not 0 <= fee <= spec["cap"]:
        raise ValueError("存在额外请求或费用异常")
    proof = dict(
        manifest=policy.fingerprint(spec), database=launch40.database_hash(FOLDER),
        count=len(results), calls=count, retries=count - len(results), cost=fee,
        remaining=round(spec["combinedLimit"] - sum(spec["previousSpend"].values()) - fee, 10),
        results=policy.fingerprint(results), valid=sum(x["valid"] for x in results),
        requested=sum(x["thinking"] for x in results), observed=sum(x["observed"] for x in results),
        truncated=sum(x["truncated"] for x in results),
    )
    path = FOLDER / "verified.json"
    if not path.exists():
        with path.open("x", encoding="utf8") as file:
            json.dump(proof, file, ensure_ascii=False, indent=2)
    if launch29.read(path) != proof:
        raise ValueError("复核结果有变化")
    OUTPUT.mkdir(exist_ok=True, parents=True)
    (OUTPUT / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), "utf8")
    print(json.dumps(proof))


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec, queue = prepare(plan)
    print(len(queue), "预算上限", spec["cap"], "题目指纹", spec["questions"], flush=True)
    if not (args.live or args.verify):
        return
    if args.verify and not (FOLDER / "study.sqlite").exists():
        raise ValueError("没有已保存的回执")
    with launch21.exclusive(FOLDER):
        archive(spec)
        if args.live:
            dispatch(plan, spec, queue)
        verify(plan, spec, queue)


if __name__ == "__main__":
    main()
