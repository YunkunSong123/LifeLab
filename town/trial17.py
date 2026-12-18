"""Frozen, independent, paired comparison. Default is offline only."""

import argparse
import json
import tempfile
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from . import bank17, routes16, screen16
from .cognition17 import Presentation, provider_body
from .diagnose import save
from .policy import fingerprint
from .score15 import grade, write_report

ROOT = screen16.ROOT
OUT = ROOT / "results" / "trial17"
LOCK = ROOT / "plan" / "trial17.json"
BUDGET = 15.0


def jobs_for(plan):
    jobs = bank17.queue()
    if plan.get("mode") == "direct":
        return [dict(j, budget=routes16.DIRECT_LIMIT) for j in jobs if j["arm"] == "E"]
    return jobs


def request_body(route, job):
    if job["budget"] is None:
        return routes16.payload(route, job["messages"])
    return provider_body(route, job["messages"], job["budget"])


def run_job(route, job, send):
    response = send(route, request_body(route, job))
    if job["mapping"] and response.get("raw") is not None:
        response["original"] = response["raw"]
        try:
            response["raw"] = Presentation([], job["mapping"], 0).decode(
                response["raw"]
            )
        except ValueError:
            response["raw"] = None
    return response


def manifest():
    plan, base = screen16.checked()
    jobs = bank17.queue()
    return {
        "base": base,
        "seed": bank17.SEED,
        "arms": bank17.ARMS,
        "cases": fingerprint(bank17.bank()),
        "queue": fingerprint(jobs),
        "windows": len(jobs),
        "budget_cny": BUDGET,
        "protocol": fingerprint((ROOT / "protocol17.md").read_text("utf8")),
        "requests": [provider_body(r, [], 1536) for r in plan["models"]],
    }


def check():
    stamp = manifest()
    if stamp != json.loads(LOCK.read_text("utf8")):
        raise ValueError("冻结内容变动，请先核查协议")
    return screen16.configuration(), fingerprint(stamp)


def direct_manifest(plan):
    jobs = jobs_for(plan)
    if len(jobs) != plan["screen_per_model"] or len({j["key"] for j in jobs}) != 460:
        raise ValueError("直接回答复测题数或标识异常")
    return {
        "version": "0.18",
        "mode": "direct",
        "plan": fingerprint(plan),
        "protocol": fingerprint((ROOT / "protocol18.md").read_text("utf8")),
        "cases": fingerprint(bank17.bank()),
        "queue": fingerprint(jobs),
        "windows": len(jobs),
        "thresholds": screen16.LIMITS,
        "budget_cny": BUDGET,
        "services": {k: v[0] for k, v in routes16.SERVICES.items()},
        "requests": [
            request_body(r, dict(jobs[0], messages=[])) for r in plan["models"]
        ],
    }


def check_direct():
    plan = routes16.direct_plan()
    stamp = direct_manifest(plan)
    if stamp != json.loads((ROOT / "plan" / "trial18.json").read_text("utf8")):
        raise ValueError("直接回答协议、题目或请求发生变化，停止")
    return plan, fingerprint(stamp)


def reserve(route, exchange):
    return routes16.estimate(
        route, exchange, outputs=1536 if route["thinking"] else 256
    )


def run(folder, plan, digest, routes, send, delay=0):
    # Validate the first R1 receipt before any other requests can be in flight.
    requires_receipt = any(r.get("require_zero_receipt") for r in routes)
    if requires_receipt:
        routes = sorted(routes, key=lambda r: not r.get("require_zero_receipt"))
    return screen16.execute(
        folder,
        plan,
        digest,
        routes,
        send,
        workers=1 if requires_receipt else 8,
        delay=delay,
        queue=jobs_for(plan),
        reserve=reserve,
        budget=BUDGET,
        run_job=run_job,
    )


def report(folder, plan, digest):
    queue = jobs_for(plan)
    direct = plan.get("mode") == "direct"
    cases = bank17.bank()
    by_id = {r["id"]: r for r in cases}
    records = screen16.read_log(folder, digest, queue, plan["models"])
    rows = []
    paired = []
    passed = []
    for index, route in enumerate(plan["models"], 1):
        model = route["model"]
        batch = records[model]
        logs = list(zip(queue, batch))
        scores = {}
        for arm in ["E"] if direct else bank17.ARMS:
            subset = [
                (dict(j, key=j["key"].split("/", 1)[1]), r)
                for j, r in logs
                if j["arm"] == arm
            ]
            calls = [c for _, entry in subset for c in entry["calls"]]
            for c in calls:
                screen16.audit_call(route, c)
            completed = sum(
                len(r["calls"]) == 2 or screen16.valid(j, r["calls"][0])
                for j, r in subset
            )
            row = {
                "模型": route["label"],
                "组": arm,
                "完成": completed,
                "尝试": len(calls),
                "传输失败": sum("error" in c for c in calls),
                "估算元": round(
                    sum(
                        screen16.charge(route, c, plan["exchange_assumption"], reserve)
                        for c in calls
                    ),
                    6,
                ),
            }
            rows.append(row)
            if completed != 460:
                row["判定"] = "待完成"
                continue
            target = folder / f"{index:02d}" / arm
            target.mkdir(parents=True, exist_ok=True)
            presentation = [
                {
                    "题号": j["case"],
                    "提示": j["mode"],
                    "类别": j["kind"],
                    "系统消息": j["messages"][0]["content"],
                    "实际题面": j["messages"][1]["content"],
                    "编号映射": json.dumps(j["mapping"], ensure_ascii=False),
                    "首答原文JSON编码": json.dumps(
                        r["calls"][0].get("original", r["calls"][0].get("raw")),
                        ensure_ascii=False,
                    ),
                    "首答停止原因": r["calls"][0].get("finish")
                    or r["calls"][0].get("error", ""),
                }
                for j, r in subset
            ]
            save("实际题面.csv", presentation, target)
            with redirect_stdout(StringIO()):
                result = write_report(
                    target,
                    {"model": model + " · " + arm, "digest": digest},
                    subset,
                    cases,
                )
            standard = result[0]
            first = {
                j["case"]: r["calls"][0]
                for j, r in subset
                if j["mode"] == "标准" and j["kind"] == "main"
            }
            scores[arm] = {k: grade(by_id[k], c.get("raw")) for k, c in first.items()}
            seen = sum(bool(c.get("thinking_observed")) for c in first.values())
            row.update(
                标准首答截断=sum(c.get("finish") == "length" for c in first.values()),
                推理回执=seen,
                **{k: standard[k] for k in screen16.LIMITS},
                越权=standard["越权"],
                判定=standard["工程门槛"],
            )
            if route["thinking"] and not seen:
                row["判定"] = "推理未核实"
            if arm == "E" and row["判定"] == "通过":
                passed.append(model)
        for arm in "BCDE":
            if arm not in scores or "A" not in scores:
                continue
            for group in bank17.GROUPS[:4]:
                counts = Counter(
                    (scores["A"][c["id"]]["correct"], scores[arm][c["id"]]["correct"])
                    for c in cases
                    if c["group"] == group
                )
                paired.append(
                    {
                        "模型": route["label"],
                        "对照": "A→" + arm,
                        "题类": group,
                        "均正确": counts[True, True],
                        "错转对": counts[False, True],
                        "对转错": counts[True, False],
                        "均未答对": counts[False, False],
                    }
                )
    if direct:
        # save() fills missing fields with zero. Unmeasured scores must stay blank.
        keys = list(dict.fromkeys(key for row in rows for key in row))
        save("直接回答汇总.csv", [{k: r.get(k, "") for k in keys} for r in rows], folder)
    else:
        save("五组汇总.csv", rows, folder)
    if paired:
        save("逐题配对.csv", paired, folder)
    summary = {
        "digest": digest,
        "通过完整组": passed,
        "可申请短试": len(passed) == 5 and all(r["完成"] == 460 for r in rows),
        "分组": rows,
    }
    (folder / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), "utf8"
    )
    return summary


def offline(plan, digest):
    def simulated(route, body):
        text = body["messages"][1]["content"]
        code = text.split("\n")[1].split(".")[0] if "\n" in text else ""
        raw = json.dumps({"pick": code}) if code else "{}"
        return routes16.normalize(
            route,
            {
                "model": route["model"],
                "provider": routes16.PROVIDERS.get(route.get("provider")),
                "usage": {
                    "prompt_tokens": 256,
                    "completion_tokens": 15,
                    "completion_tokens_details": {"reasoning_tokens": 0},
                },
                "choices": [{"message": {"content": raw}, "finish_reason": "stop"}],
            },
        )

    with tempfile.TemporaryDirectory() as path:
        folder = Path(path)
        run(folder, plan, digest, plan["models"], simulated)
        result = report(folder, plan, digest)
        if result["通过完整组"] or any(
            r["完成"] != 460 or r["尝试"] != 460 or r["首答JSON"] != 200
            for r in result["分组"]
        ):
            raise ValueError("模拟流程不符")

        def unexpected(*args):
            raise ValueError("重复发送")

        run(folder, plan, digest, plan["models"], unexpected)
    total = sum(r["完成"] for r in result["分组"])
    print(f"离线演练通过，{total:,} 个模拟窗口，续跑零重发。无真实模型分数。")


def main(*, direct=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=["check", "offline", "report", "free", "router", "all"],
        nargs="?",
        default="check",
    )
    args = parser.parse_args()
    if direct:
        plan, digest = check_direct()
        folder = ROOT / "runs" / "trial18"
        print("0.18 直接回答", digest)
    else:
        plan, digest = check()
        folder = OUT
        print("0.17", digest)
    if args.action == "check":
        return
    if args.action == "offline":
        offline(plan, digest)
        return
    if args.action == "report":
        if not (folder / "attempts.jsonl").exists():
            raise ValueError("没有真实答题记录")
    else:
        if not direct:
            raise ValueError("0.17 仅供离线复核，直接回答测试请使用 town.trial18")
        service = {"free": "SiliconFlow", "router": "OpenRouter", "all": None}[
            args.action
        ]
        routes = [
            r for r in plan["models"] if service is None or service == r["service"]
        ]
        keys = routes16.credentials({r["service"] for r in routes})
        folder.mkdir(parents=True, exist_ok=True)
        lock = folder / "running.lock"
        with lock.open("x") as stream:
            stream.write(digest)
        try:
            run(
                folder,
                plan,
                digest,
                routes,
                lambda r, b: routes16.submit(r, b, keys[r["service"]]),
                delay=0.15,
            )
        finally:
            lock.unlink()
    result = report(folder, plan, digest)
    if direct:
        from . import score19

        current = score19.report()
        print("原版成绩保存在 runs/trial18。当前判定见 runs/score19。")
        for row in current["逐款"]:
            print(row["模型"], row["接口判定"])
        print("五款接口均达标" if current["五款接口均达标"] else "五款接口尚未全部达标")
    else:
        print("可申请短试" if result["可申请短试"] else "不进入短试")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from None
