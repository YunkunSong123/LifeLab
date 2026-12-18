"""Versioned admission evidence. Original 0.18 receipts remain immutable."""

import getpass
import json
import sys
import time

from . import bank17, holdout21, routes16, score19, screen16, trial17
from .policy import fingerprint

ROOT = screen16.ROOT
BASE = ROOT / "runs" / "admission21"


def plan21():
    plan, _ = trial17.check_direct()
    extra = json.loads((ROOT / "plan" / "replacement21.json").read_text("utf8"))
    if extra != {
        "model": "THUDM/GLM-4-9B-0414",
        "label": "GLM-4 9B 0414",
        "currency": "CNY",
        "service": "SiliconFlow",
        "thinking": False,
        "input": 0,
        "output": 0,
        "max_tokens": 256,
    }:
        raise ValueError("禁止推理或改动输出上限")
    plan["models"][1] = extra
    if len({r["model"] for r in plan["models"]}) != 5:
        raise ValueError("模型重复")
    return plan


def group(name):
    plan, old = trial17.check_direct()
    if name == "core":
        del plan["models"][1]
    else:
        plan = plan21()
        plan["models"] = plan["models"][1:2]
    jobs = trial17.jobs_for(plan) if name == "extra" else holdout21.queue()
    stamp = fingerprint([name, old, plan, jobs, score19.LIMITS])
    return BASE / name, plan, jobs, stamp


def inspect(name):
    folder, plan, jobs, stamp = group(name)
    if (folder / "running.lock").exists():
        raise ValueError("准入正在执行")
    batches = screen16.read_log(folder, stamp, jobs, plan["models"])
    spent = 0
    rows = []
    for route in plan["models"]:
        batch = batches[route["model"]]
        for record in batch:
            for call in record["calls"]:
                screen16.audit_call(route, call)
                spent += screen16.charge(
                    route, call, plan["exchange_assumption"], trial17.reserve
                )
        if name == "extra":
            cases = {c["id"]: c for c in bank17.bank()}
            row, _ = score19.evaluate(route, jobs, batch, cases)
        else:
            row = holdout21.evaluate(route, jobs, batch)
        rows.append(row)
    return rows, spent


def report():
    rows = score19.report()["逐款"]
    extra, cost = inspect("extra")
    rows[1] = extra[0]
    fresh, partial = inspect("core")
    fifth, more = inspect("fresh")
    fresh.insert(1, fifth[0])
    result = {
        "基础": rows,
        "新题": fresh,
        "准入估算元": cost + partial + more,
        "通过": all(item["接口判定"] == "达标" for item in rows + fresh),
    }
    BASE.mkdir(parents=True, exist_ok=True)
    (BASE / "summary.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), "utf8"
    )
    return result


def keys_for(routes):
    keys = {}
    for service in sorted({r["service"] for r in routes}):
        try:
            keys.update(routes16.credentials({service}))
        except ValueError:
            if not sys.stdin.isatty():
                raise
            key = getpass.getpass(service + " (hidden): ").strip()
            if not key or not key.isascii() or any(c.isspace() for c in key):
                raise ValueError("密钥格式无效")
            keys[service] = key
    return keys


def run(name, keys):
    folder, plan, jobs, digest = group(name)
    routes = plan["models"]
    folder.mkdir(parents=True, exist_ok=True)
    lock = folder / "running.lock"
    with lock.open("x") as f:
        f.write(digest)
    try:
        for cycle in range(3):
            try:
                screen16.execute(
                    folder,
                    plan,
                    digest,
                    routes,
                    lambda r, b: routes16.submit(r, b, keys[r["service"]]),
                    workers=6 if name == "core" else 4,
                    delay=(0.16 if name == "core" else 0.40) + cycle * 0.15,
                    queue=jobs,
                    reserve=trial17.reserve,
                    budget=0.9 if name == "core" else 1.0,
                    run_job=trial17.run_job,
                )
                break
            except ValueError as exc:
                if not str(exc).startswith("服务限流") or cycle == 2:
                    raise
                time.sleep(65)
    finally:
        lock.unlink()
    rows, cost = inspect(name)
    print(
        name,
        round(cost, 5),
        [
            (r["模型"], r.get("原始JSON"), r.get("有效编号"), r["接口判定"])
            for r in rows
        ],
    )
    return all(r["接口判定"] == "达标" for r in rows)


if __name__ == "__main__":
    mode = sys.argv[1:]
    if mode == ["core"]:
        run("core", keys_for(group("core")[1]["models"]))
    elif mode == ["extra"]:
        keys = keys_for(group("extra")[1]["models"])
        if run("extra", keys):
            run("fresh", keys)
    else:
        print(report())
