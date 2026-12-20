"""Separate, capped smoke test. Only the synthetic messages below may be sent."""

import json
import math
from contextlib import closing
from pathlib import Path

from .. import admit21, launch21, meter21, policy, routes16, screen16, server
from ..v48c.recovery import read_only
from ..v49c.limits import QWEN
from . import feather

FOLDER = launch21.ROOT / "runs/probe49e"
CAP = 0.05
CASES = (
    (
        "只返回 JSON 对象。",
        "选出最大数的编号，返回字段 pick。编号 312 对应 2，编号 275 对应 8。",
        "275",
    ),
    (
        "Output a JSON object with a single key pick.",
        "Return the three digits 582 as a string.",
        "582",
    ),
    # An incompatible provider may accept response_format but ignore it.
    ("Answer concisely.", "Give just the English word hello by itself. No JSON.", None),
)


def settings():
    plan = admit21.plan21()
    qwen = next(row for row in plan["models"] if row["model"] == QWEN)
    return {
        "models": [feather.route_for(qwen)],
        "exchange_assumption": plan["exchange_assumption"],
        "endpoint": feather.ENDPOINT,
        "cases": policy.fingerprint(CASES),
        "cap": CAP,
    }


def messages(index):
    system, prompt, _ = CASES[index]
    return [{"role": "system", "content": system}, {"role": "user", "content": prompt}]


def verify_call(call, expected):
    if (
        call.get("error")
        or call.get("refusal")
        or call.get("finish") != "stop"
        or call.get("cost") is None
        or not call.get("input")
        or not call.get("output")
    ):
        raise ValueError("渠道验证未获得完整、可核价的直接回答")
    try:
        answer = json.loads(call["raw"])
    except (TypeError, ValueError):
        raise ValueError("渠道未按 JSON 对象格式返回，保留原渠道") from None
    if not isinstance(answer, dict) or (
        expected and str(answer.get("pick")) != expected
    ):
        raise ValueError("渠道未通过受控选择题或 JSON 格式核验")


def proof(folder=FOLDER):
    plan = settings()
    route = plan["models"][0]
    rate = plan["exchange_assumption"]
    if not (folder / "study.sqlite").is_file():
        raise ValueError("Featherless 尚未完成独立渠道验证")
    with read_only(folder) as db, feather.protocol():
        if db.execute("SELECT spec FROM meta").fetchall() != [(policy.encode(plan),)]:
            raise ValueError("渠道验证规则发生变化")
        rows = db.execute(
            "SELECT k,model,digest,fee,reply FROM calls ORDER BY rowid"
        ).fetchall()
        verified = []
        passed = set()
        for key, model, digest, fee, blob in rows:
            old_check = key in ("0", "diag1")
            i = 0 if old_check else int(key.removeprefix("checked/"))
            expected = routes16.payload(route, messages(i))
            if (key, model, digest) != (
                key if old_check else f"checked/{i}",
                QWEN,
                policy.fingerprint(expected),
            ) or not blob:
                raise ValueError("渠道样例、模型或回执有误")
            call = server.unpack(blob)
            if old_check:
                if not call.get("halt") or not call.get("error"):
                    raise ValueError("旧诊断回执异常")
            else:
                screen16.audit_call(route, call, input_limit=4096)
                verify_call(call, CASES[i][2])
                passed.add(i)
            actual = screen16.charge(route, call, rate, meter21.reserve)
            if not math.isclose(fee, actual, rel_tol=0, abs_tol=1e-12):
                raise ValueError("样例账本费用有误")
            verified.append(policy.fingerprint([digest, fee, call]))
        if passed != set(range(len(CASES))):
            raise ValueError("渠道验证尚未全部完成")
        spent = round(sum(row[3] for row in rows), 10)
        if not 0 < spent <= CAP:
            raise ValueError("渠道验证费用不符")
        return {
            "passed": len(passed),
            "feeCNY": spent,
            "proof": policy.fingerprint(verified),
        }


def exercise(folder: Path, send):
    plan = settings()
    with launch21.exclusive(folder), feather.protocol():
        journal = meter21.Journal(folder / "study.sqlite", plan)
        with closing(journal.db) as db:
            meter = meter21.Meter(journal, plan, CAP, send)
            for index, (_, _, expected) in enumerate(CASES):
                key = f"checked/{index}"
                meter(key, QWEN, messages(index))
                blob = db.execute(
                    "SELECT reply FROM calls WHERE k=?", (key,)
                ).fetchone()[0]
                verify_call(server.unpack(blob), expected)
    return proof(folder)


def run():
    credential = feather.key()
    feather.catalog()
    credit = feather.account(credential)
    if float(credit) * settings()["exchange_assumption"] < CAP:
        raise ValueError("验证前账户余额不足")

    def send(route, body):
        with feather.endpoint():
            return routes16.submit(route, body, credential)

    return exercise(FOLDER, send)
