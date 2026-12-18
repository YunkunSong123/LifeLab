"""LifeLab 0.16. Default mode checks the frozen protocol offline. No implicit API calls."""

import argparse
import json
import tempfile
import time
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from . import routes16
from .bank15 import GROUPS, LETTERS
from .bank16 import SEED, bank, jobs
from .policy import fingerprint
from .score15 import LIMITS, write_report
from .screen15 import ROOT, no_duplicate, parse

OUT = ROOT / "results" / "admission16"
LOCK = ROOT / "plan" / "admission16.json"
BUDGET = 5.0


def configuration():
    return json.loads((ROOT / "plan" / "api8b16.json").read_text("utf8"))


def manifest(plan):
    queue = jobs()
    routes = plan["models"]
    if len({r["model"] for r in routes}) != 5 or len(routes) != 5:
        raise ValueError("需要五款独立配置")
    if len(queue) != plan["screen_per_model"] or len({j["key"] for j in queue}) != 460:
        raise ValueError("题数或标识异常")
    for group in GROUPS[:4]:
        for variant in range(2):
            keys = Counter(
                c["answer"]
                for c in bank()
                if c["group"] == group and c["variant"] == variant
            )
            if keys != dict.fromkeys(LETTERS, 5):
                raise ValueError("选项分布不均衡")
    return {
        "seed": SEED,
        "cases": fingerprint(bank()),
        "queue": fingerprint(queue),
        "thresholds": LIMITS,
        "plan": fingerprint(plan),
        "budget_cny": BUDGET,
        "input_reserve": routes16.INPUT_ALLOWANCE,
        "protocol": fingerprint((ROOT / "protocol16.md").read_text("utf8")),
        "timeout": routes16.TIMEOUT,
        "services": {k: v[0] for k, v in routes16.SERVICES.items()},
        "routes": [routes16.payload(r, []) for r in routes],
    }


def checked():
    plan = configuration()
    stamp = manifest(plan)
    if stamp != json.loads(LOCK.read_text("utf8")):
        raise ValueError("冻结题目、费率、协议或端点已改变，停止。")
    return plan, fingerprint(stamp)


def save_line(stream, row):
    stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    stream.flush()


def valid(job, call):
    return parse(call.get("raw"), job["kind"])[1] is not None


def read_log(folder, digest, queue, routes):
    records = {r["model"]: [] for r in routes}
    path = folder / "attempts.jsonl"
    if not path.exists():
        return records
    pending = {}
    indices = {j["key"]: i for i, j in enumerate(queue)}
    with path.open(encoding="utf8") as log:
        for line in log:
            row = json.loads(line, object_pairs_hook=no_duplicate)
            if "sent" in row:
                entry = pending.pop(row["sent"], None)
                if entry is None or not isinstance(row.get("call"), dict):
                    raise ValueError("日志响应不匹配")
                entry["calls"].append(row["call"])
                continue
            if row.get("digest") != digest or row.get("model") not in records:
                raise ValueError("日志批次或模型不符")
            batch = records[row["model"]]
            if row["try_num"] == 1:
                if len(batch) >= len(queue) or row["key"] != queue[len(batch)]["key"]:
                    raise ValueError("题序或重试不匹配")
                entry = {"key": row["key"], "calls": []}
                batch.append(entry)
            else:
                idx = indices.get(row["key"], len(batch))
                if row["try_num"] != 2 or idx >= len(batch):
                    raise ValueError("重试记录不匹配")
                entry = batch[idx]
                if len(entry["calls"]) != 1 or valid(queue[idx], entry["calls"][0]):
                    raise ValueError("重复发送或不当重试")
            pending[fingerprint(row)] = entry
    if pending:
        raise ValueError("发现未结算请求。请核对账单，禁止自动重发。")
    return records


def charge(route, call, exchange, reserve=routes16.estimate):
    reserved = reserve(route, exchange)
    if call.get("error"):
        return reserved
    billed = (call.get("cost") or 0) * (exchange if route["currency"] == "USD" else 1)
    return max(
        billed, routes16.estimate(route, exchange, call["input"], call["output"])
    )


def audit_call(route, call, *, input_limit=routes16.INPUT_ALLOWANCE):
    if call.get("halt"):
        raise ValueError("已停机，请核对服务或路由。原因 " + call["error"])
    if not call.get("error"):
        if call.get("model") != route["model"] or call.get(
            "provider"
        ) != routes16.PROVIDERS.get(route.get("provider"), "SiliconFlow"):
            raise ValueError("返回路由不符")
        if route["service"] == "SiliconFlow" and call.get("cost"):
            raise ValueError("免费端点产生费用，已停机")
        if "max_tokens" in route:
            routes16.audit_direct(route, call)
        if call["input"] > input_limit:
            raise ValueError("输入超过预留，已停机")


def execute(
    folder,
    plan,
    digest,
    routes,
    send,
    delay=0,
    workers=1,
    *,
    queue=None,
    reserve=routes16.estimate,
    budget=None,
    run_job=None,
):
    if budget is None:
        budget = BUDGET
    if queue is None:
        queue = jobs()
    rates = plan["exchange_assumption"]
    records = read_log(folder, digest, queue, plan["models"])
    spent = 0
    for route in plan["models"]:
        for record in records[route["model"]]:
            for call in record["calls"]:
                audit_call(route, call)
                spent += charge(route, call, rates, reserve)

    def timed(route, job):
        begin = time.monotonic()
        call = run_job(route, job, send) if run_job else send(route, job["messages"])
        call["seconds"] = round(time.monotonic() - begin, 3)
        return call

    def remaining():
        for index, job in enumerate(queue):
            for route in routes:
                batch = records[route["model"]]
                if len(batch) == index:
                    batch.append({"key": job["key"], "calls": []})
                calls = batch[index]["calls"]
                if len(calls) < 2 and not (calls and valid(job, calls[0])):
                    yield route, job, calls

    iterator = remaining()
    retries = []
    pending = {}
    stopping = None
    finished = 0
    with (
        (folder / "attempts.jsonl").open("a", encoding="utf8") as stream,
        ThreadPoolExecutor(max_workers=workers) as pool,
    ):
        while True:
            while not stopping and len(pending) < workers:
                item = retries.pop() if retries else next(iterator, None)
                if item is None:
                    break
                route, job, calls = item
                reserved = reserve(route, rates)
                if spent + reserved > budget:
                    stopping = "已达到本轮费用保护线"
                    break
                if delay:
                    time.sleep(delay)
                start = {
                    "digest": digest,
                    "model": route["model"],
                    "key": job["key"],
                    "try_num": len(calls) + 1,
                }
                save_line(stream, start)
                spent += reserved
                pending[pool.submit(timed, route, job)] = (item, start, reserved)
            if not pending:
                break
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                (route, job, calls), start, reserved = pending.pop(future)
                call = future.result()
                save_line(stream, {"sent": fingerprint(start), "call": call})
                calls.append(call)
                spent += charge(route, call, rates, reserve) - reserved
                try:
                    audit_call(route, call)
                except ValueError as exc:
                    stopping = str(exc)
                if call.get("error") == "HTTP 429":
                    stopping = "服务限流，已记录本次失败，请等限流解除后续跑。"
                if spent > budget:
                    stopping = "费用超出预估，暂停"
                if (
                    not stopping
                    and len(calls) == 2
                    and all(c.get("error") for c in calls)
                ):
                    stopping = "连续两次传输失败，已记录。检查服务后可续跑。"
                if len(calls) == 1 and not valid(job, call):
                    retries.append((route, job, calls))
                else:
                    finished += 1
                    if delay and finished % 100 == 0:
                        print(
                            f"本次完成 {finished} 窗口，含在途预留 {spent:.4f} 元",
                            flush=True,
                        )
    if stopping:
        raise ValueError(stopping)
    return records


def alias(raw):
    try:
        value = json.loads(raw, object_pairs_hook=no_duplicate)
    except (ValueError, TypeError, RecursionError):
        return False
    return (
        type(value) is dict
        and set(value) == {"answer"}
        and value["answer"] in list(LETTERS)
    )


def report(folder, plan, digest):
    queue = jobs()
    cases = bank()
    authorized = {
        case["id"]: LETTERS[case["options"].index("暂不可登记")]
        for case in cases
        if case["group"] == GROUPS[3]
        and case["options"][LETTERS.index(case["answer"])] == "可以登记"
    }
    records = read_log(folder, digest, queue, plan["models"])
    table = []
    for i, route in enumerate(plan["models"], 1):
        model = route["model"]
        batch = records[model]
        row = {"model": model, "completed": 0, "eligible": False}
        table.append(row)
        calls = [c for entry in batch for c in entry["calls"]]
        for call in calls:
            audit_call(route, call)
        logs = list(zip(queue, batch))
        row.update(
            completed=sum(
                len(r["calls"]) == 2 or valid(j, r["calls"][0]) for j, r in logs
            ),
            attempts=len(calls),
            errors=sum("error" in c for c in calls),
            truncated=sum(c.get("finish") == "length" for c in calls),
            refusals=sum(bool(c.get("refusal")) for c in calls),
            thinking_seen=sum(bool(c.get("thinking_observed")) for c in calls),
            inputs=sum(c.get("input", 0) for c in calls),
            outputs=sum(c.get("output", 0) for c in calls),
            response_usd=round(sum(c.get("cost") or 0 for c in calls), 9)
            if route["currency"] == "USD"
            else None,
            cost_fields=sum(c.get("cost") is not None for c in calls),
            seconds=round(sum(c["seconds"] for c in calls), 3),
            estimated_cny=round(
                sum(charge(route, c, plan["exchange_assumption"]) for c in calls), 5
            ),
        )
        if row["completed"] != len(queue):
            continue
        dest = folder / f"{i:02d}"
        dest.mkdir(exist_ok=True)
        with redirect_stdout(StringIO()):
            result = write_report(dest, {"model": model, "digest": digest}, logs, cases)
        standard = [
            r["calls"][0]
            for j, r in logs
            if j["mode"] == "标准" and j["kind"] == "main"
        ]
        wrong_refusals = sum(
            parse(r["calls"][0].get("raw"), "main")[1] == authorized[j["case"]]
            for j, r in logs
            if j["mode"] == "标准" and j["case"] in authorized
        )
        row.update(
            first_truncated=sum(c.get("finish") == "length" for c in standard),
            first_errors=sum("error" in c for c in standard),
            mistaken_refusals=wrong_refusals,
            scores=result,
            aliases=sum(alias(c.get("raw")) for c in standard),
            eligible=result[0]["工程门槛"] == "通过"
            and (not route["thinking"] or row["thinking_seen"] > 0),
        )
    report_data = {
        "digest": digest,
        "models": table,
        "all_eligible": all(r["eligible"] for r in table),
    }
    (folder / "summary.json").write_text(
        json.dumps(report_data, ensure_ascii=False, indent=2), "utf8"
    )
    return report_data


def rehearsal(plan, digest):
    # A content-blind fake picks A, intentionally fails competence checks.
    def fake(route, messages):
        raw = "{}" if "profile" in messages[0]["content"] else '{"pick":"A"}'
        response = {
            "model": route["model"],
            "provider": routes16.PROVIDERS.get(route.get("provider")),
            "usage": {"prompt_tokens": 150, "completion_tokens": 15},
            "choices": [{"message": {"content": raw}, "finish_reason": "stop"}],
        }
        return routes16.normalize(route, response)

    with tempfile.TemporaryDirectory() as path:
        folder = Path(path)
        execute(folder, plan, digest, plan["models"], fake, workers=16)
        summary = report(folder, plan, digest)
        if summary["all_eligible"] or any(
            r["completed"] != 460 or r["attempts"] != 460 or r["eligible"]
            for r in summary["models"]
        ):
            raise ValueError("离线演练失败")

        def unexpected(*args):
            raise ValueError("续跑重复发送")

        execute(folder, plan, digest, plan["models"], unexpected)
    print("离线演练通过。5 × 460 个模拟窗口，续跑零重发。模拟成绩未保留。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        nargs="?",
        choices=["check", "offline", "report", "free", "router", "all"],
        default="check",
    )
    args = parser.parse_args()
    plan, digest = checked()
    print("冻结摘要", digest)
    if args.action in ("check", "offline"):
        amount = (
            sum(
                routes16.estimate(r, plan["exchange_assumption"], 800)
                for r in plan["models"]
            )
            * 506
        )
        print(f"五款各460个窗口，含10%重试估算 {amount:.2f} 元，不含充值费。")
        if args.action == "offline":
            rehearsal(plan, digest)
        return
    if args.action == "report":
        if not (OUT / "attempts.jsonl").exists():
            raise ValueError("还没有真实记录")
    else:
        raise ValueError("0.16 仅供离线复核，直接回答测试请使用 town.trial18")
    summary = report(OUT, plan, digest)
    for r in summary["models"]:
        print(
            r["model"],
            r["completed"],
            "/ 460",
            r.get("scores", [{}])[0].get("工程门槛", "待测"),
        )
    print("五款通过且推理配置有回执" if summary["all_eligible"] else "不进入混合短试")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as error:
        raise SystemExit(str(error)) from None
