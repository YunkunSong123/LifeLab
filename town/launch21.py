"""One 7-day pilot and two isolated formal worlds. Default is local inspection."""

import argparse
import hashlib
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from . import admit21, batch21, demo17, engine, probes21, routes16, server
from .meter21 import Journal, Meter
from .policy import fingerprint

ROOT = admit21.ROOT
STAGES = {
    "offline": ([210701], 7),
    "pilot": ([210701], 7),
    "formal": ([210801, 210802], 1080),
}


def location(stage):
    return ROOT / "runs" / (stage + "24")


def specification(stage, plan):
    seeds, days = STAGES[stage]
    files = (
        "engine",
        "clockwork",
        "policy",
        "community",
        "society",
        "economy",
        "structure",
        "industry",
        "cognition17",
        "feedback20",
        "measure17",
        "probes21",
        "batch21",
        "routes16",
        "branches",
        "household",
        "resilience",
        "schedule",
        "institutions",
        "shocks",
        "meter21",
        "format22",
    )
    return {
        "stage": stage,
        "days": days,
        "models": plan["models"],
        "defaults": engine.DEFAULTS,
        "assignments": {
            str(seed): batch21.AgentSession(100, seed, plan=plan).routes
            for seed in seeds
        },
        "source": {
            name: hashlib.sha256(
                (ROOT / "town" / (name + ".py")).read_bytes()
            ).hexdigest()
            for name in files
        },
    }


@contextmanager
def exclusive(folder):
    folder.mkdir(exist_ok=True, parents=True)
    handle = (folder / "writer.lock").open("a+b")
    try:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        handle.close()


def simulated(route, body):
    if (
        "选项" in body["messages"][1]["content"]
        and body["messages"][1]["content"].startswith("{")
        and "本人账本" in body["messages"][1]["content"]
    ):
        raw = demo17.first_visible(route["model"], body["messages"], 256)
    else:
        raw = "{}"
    return {
        "model": route["model"],
        "provider": routes16.PROVIDERS.get(route.get("provider"), "SiliconFlow"),
        "input": 1000,
        "output": 10,
        "raw": raw,
        "finish": "stop",
        "cost": None,
        "reasoning_tokens": 0,
    }


def simulate(
    stage, plan, journal, meter, workers=16, *, work_info=False, survival=False
):
    if work_info and stage != "formal":
        raise ValueError("对照使用独立程序")
    folder = Path(journal.db.execute("PRAGMA database_list").fetchone()[2]).parent
    if survival and not work_info:
        raise ValueError("生存版需要工作信息增强")
    seeds, days = STAGES[stage]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i, seed in enumerate(seeds, 1):
            w = journal.latest(i)
            session = batch21.Session(100, seed, plan, pool, meter)
            if w is None:
                settings = {"survival26": True} if survival else None
                w = engine.create(100, seed, settings)
                baseline = (
                    probes21.collect(w, session.routes, pool, meter)
                    if stage == "formal"
                    else {}
                )
                journal.checkpoint(i, w, {}, baseline)
            while w["day"] < days:
                if survival and not any(p["alive"] for p in w["people"]):
                    break
                if (folder / "PAUSE").is_file():
                    raise ValueError("已在日界暂停。移除 PAUSE 文件后可继续。")
                start = time.monotonic()
                if survival:
                    from .survival26 import SurvivalSession

                    session = SurvivalSession(w, plan, pool, meter)
                elif work_info:
                    from .work25 import InformedSession

                    session = InformedSession(w, plan, pool, meter)
                else:
                    session = batch21.Session(100, seed, plan, pool, meter)
                engine.advance(w, decisions=session)
                if len(session.log) > 300 or any(
                    sum(p["minutes"].values()) != 1440
                    for p in w["people"]
                    if p["alive"] and p["born"] != w["day"]
                ):
                    raise ValueError("决策次数或日程异常")
                surveys = probes21.collect(w, session.routes, pool, meter)
                journal.checkpoint(i, w, session.log, surveys)
                counts = Counter(row["status"] for row in session.log.values())
                print(
                    stage,
                    i,
                    w["day"],
                    dict(counts),
                    round(meter.spent, 5),
                    round(time.monotonic() - start, 1),
                    flush=True,
                )


def count_decision(counts, record):
    """Separate corrections from normal phase changes, and cancellation from passing."""
    from . import confirm33

    phases = record.get("phases31", [])
    review = record.get("confirmation33", {})
    checks = review.get("checks", [])
    missed = confirm33.missed_fields(record)
    if missed:
        counts["技术未执行"] += len(missed)
        counts["技术未执行窗口"] += 1
    if phases:
        retries = sum(step["attempt"] > 1 for step in phases)
    else:
        retries = record.get("answerNumber", len(record["attempts"])) - 1
    if review:
        stages = [*checks, review.get("scope34", {})]
        extra = sum(max(0, len(step.get("attempts", [])) - 1) for step in stages)
        counts["复核重试"] += extra
        retries += extra
        counts["明确撤回事项"] += sum(check["decision"] == "撤回" for check in checks)
        counts["交易方向拦截"] += sum(
            check["decision"] not in ("确认", "撤回", confirm33.TECHNICAL)
            for check in checks
        )
    counts["重试"] += retries
    counts["窗口"] += 1
    counts["回退"] += record["status"] == "fallback"
    counts["附言"] += bool(record["result"][1])
    counts[record["key"].split("/")[-1]] += 1
    passed = record["status"] == "valid" and record["result"][0] == "pass"
    if record.get("socialMiss36") or any(
        check["field"] in ("social", "crew")
        and check["decision"] == confirm33.TECHNICAL
        for check in checks
    ):
        passed = False
    if passed:
        if any(
            check["field"] in ("social", "crew") and check["decision"] != "确认"
            for check in checks
        ):
            counts["复核后未执行主行动"] += 1
            passed = False
        elif phases and phases[-1]["phase"] == "target":
            counts["选对象时撤回"] += 1
            passed = False
    counts["主动放弃"] += passed


def summarize(journal, stage, plan):
    db = journal.db
    groups = {r["model"]: Counter() for r in plan["models"]}
    for key, model, fee, reply in db.execute("SELECT k,model,fee,reply FROM calls"):
        c = groups[model]
        call = server.unpack(reply)
        c["请求"] += 1
        if "/net/" in key:
            c["网络重试"] += 1
        if "/probe/" in key:
            c["问卷请求"] += 1
        c["估算元"] += fee
        c["输入"] += call.get("input", 0)
        c["输出"] += call.get("output", 0)
        c["最长输入"] = max(c["最长输入"], call.get("input", 0))
        c["截断"] += call.get("finish") == "length"
        c["传输错误"] += bool(call.get("error"))
        c["检测到推理"] += bool(call.get("thinking_observed"))
    assignments = {}
    for log, surveys, seed in db.execute(
        "SELECT log,surveys,seed FROM decisions LEFT JOIN worlds USING(id)"
    ):
        for record in server.unpack(log).values():
            count_decision(groups[record["route"]], record)
        for actor, responses in server.unpack(surveys).items():
            if seed not in assignments:
                assignments[seed] = batch21.AgentSession(100, seed, plan=plan).routes
            c = groups[assignments[seed][int(actor)]]
            for response in responses:
                c["问卷题数"] += 1
                c["问卷/" + response["status"]] += 1
    elapsed, spent = db.execute(
        "SELECT max(started+elapsed)-min(started),sum(fee) FROM calls"
    ).fetchone()
    days = [
        r[0] for r in db.execute("SELECT max(day) FROM frames GROUP BY id ORDER BY id")
    ]
    return {
        "阶段": stage,
        "天数": days,
        "历时秒": elapsed,
        "估算元": spent,
        "模型": groups,
        "协议摘要": fingerprint(specification("pilot", plan)),
    }


def require_pilot(plan):
    folder = location("pilot")
    if not (folder / "study.sqlite").is_file():
        raise ValueError("缺少混合短试")
    with exclusive(folder):
        journal = Journal(folder / "study.sqlite", specification("pilot", plan))
        try:
            info = summarize(journal, "pilot", plan)
            if info["天数"] != [7] or any(
                not r["窗口"] or r["检测到推理"] for r in info["模型"].values()
            ):
                raise ValueError("混合短试不完整")
            evidence = json.loads((folder / "verified.json").read_text("utf8"))
            if (
                evidence["统计"] != fingerprint(info)
                or evidence["协议"] != info["协议摘要"]
            ):
                raise ValueError("短试回放证据与当前统计不一致")
            return info
        finally:
            journal.db.close()


def informed_spec(plan):
    spec = specification("formal", plan)
    spec["stage"] = "formal25"
    spec["source"]["work25"] = fingerprint((ROOT / "town/work25.py").read_text("utf8"))
    spec["source"]["runner"] = fingerprint(
        (ROOT / "town/launch21.py").read_text("utf8")
    )
    return spec


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=[*STAGES, "check"], default="check", nargs="?")
    parser.add_argument("--budget", type=float)
    parser.add_argument("--start-formal", action="store_true")
    parser.add_argument("--work-info", action="store_true")
    args = parser.parse_args()
    stage = args.stage
    if args.work_info and stage not in ("check", "formal"):
        raise ValueError("工作信息对照请使用 town.compare25")
    plan = admit21.plan21()
    if stage == "formal" and (not args.start_formal or args.budget is None):
        raise ValueError("正式运行需要明确启动标志和人民币总预算")
    if stage == "offline":
        limit = 5
        submit = simulated
    else:
        result = admit21.report()
        if not result["通过"]:
            raise ValueError("五款模型尚未全部通过两组接口检查")
        if stage in ("formal", "check"):
            frozen = json.loads((ROOT / "plan" / "formal24.json").read_text("utf8"))
            if fingerprint(frozen) != fingerprint(specification("formal", plan)):
                raise ValueError("正式实验配置与预登记不符")
            info = require_pilot(plan)
            if args.work_info:
                from .report25 import report

                frozen = json.loads((ROOT / "plan" / "formal25.json").read_text("utf8"))
                if fingerprint(frozen) != fingerprint(informed_spec(plan)):
                    raise ValueError("信息增强版配置与登记不符")
                info = report()["信息增强"]["合计"]
            if stage == "check":
                print(json.dumps(info, ensure_ascii=False, indent=2))
                return
        limit = args.budget
        if stage == "pilot":
            prior = 0
            for name in ("pilot21", "pilot22", "pilot23"):
                previous = ROOT / "runs" / name
                if previous.exists():
                    prior += json.loads((previous / "summary.json").read_text("utf8"))[
                        "估算元"
                    ]
            limit = 5 - result["准入估算元"] - prior
        keys = admit21.keys_for(plan["models"])

        def submit(route, body):
            return routes16.submit(route, body, keys[route["service"]])

    folder = ROOT / "runs" / "formal25" if args.work_info else location(stage)
    with exclusive(folder):
        spec = informed_spec(plan) if args.work_info else specification(stage, plan)
        journal = Journal(folder / "study.sqlite", spec)
        try:
            (folder / "manifest.json").write_text(
                json.dumps(spec, ensure_ascii=False, indent=2), "utf8"
            )
            meter = Meter(journal, plan, limit, submit, stage == "offline")
            simulate(stage, plan, journal, meter, work_info=args.work_info)
            summary = summarize(journal, stage, plan)
            if args.work_info:
                summary.update(阶段="formal25", 协议摘要=fingerprint(spec))
            (folder / "summary.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2), "utf8"
            )
            print("已完成", stage, summary["天数"], round(meter.spent, 5))
        finally:
            journal.db.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
