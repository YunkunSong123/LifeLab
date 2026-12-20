"""Metered and replayable synthetic GLM checks. No world messages."""

import time
from contextlib import closing

from .. import admit21, launch21, meter21, policy, routes16, screen16, server
from ..v48c.recovery import read_only
from ..v49e import feather
from ..v49e import probe as original
from . import glm

FOLDER = launch21.ROOT / "runs/probe49j"
CAP = 0.08


def settings():
    plan = admit21.plan21()
    route = next(r for r in plan["models"] if r["model"] == glm.GLM)
    return {
        "models": [glm.paid(route)],
        "exchange_assumption": plan["exchange_assumption"],
        "endpoint": feather.ENDPOINT,
        "wire": glm.WIRE,
        "cap": CAP,
        "cases": policy.fingerprint(original.CASES),
    }


def proof():
    plan = settings()
    route = plan["models"][0]
    with read_only(FOLDER) as db, feather.protocol(), glm.wire():
        if db.execute("select spec from meta").fetchall() != [(policy.encode(plan),)]:
            raise ValueError("GLM 验证条件不一致")
        rows = db.execute(
            "select k,model,digest,fee,reply from calls order by rowid"
        ).fetchall()
        verified = []
        retry = 0
        passed = 0
        for key, model, digest, fee, blob in rows:
            i = passed
            body = routes16.payload(route, original.messages(i))
            if (key, model, digest) != (
                str(i) if retry == 0 else f"{i}/net/{retry}",
                glm.GLM,
                policy.fingerprint(body),
            ) or not blob:
                raise ValueError("GLM 验证请求不一致")
            call = server.unpack(blob)
            screen16.audit_call(route, call, input_limit=4096)
            if call.get("error") == "HTTP 429":
                retry += 1
            else:
                original.verify_call(call, original.CASES[i][2])
                passed += 1
                retry = 0
            if fee != screen16.charge(
                route, call, plan["exchange_assumption"], meter21.reserve
            ):
                raise ValueError("GLM 验证计费不一致")
            verified.append(policy.fingerprint([digest, fee, call]))
        spent = round(sum(row[3] for row in rows), 10)
        if passed != len(original.CASES) or not 0 < spent <= CAP:
            raise ValueError("GLM 验证不完整或费用不符")
        return {
            "passed": passed,
            "rejections": len(rows) - passed,
            "feeCNY": spent,
            "proof": policy.fingerprint(verified),
        }


def run():
    key = feather.key()
    glm.catalog()
    plan = settings()
    if float(feather.account(key)) * plan["exchange_assumption"] < CAP:
        raise ValueError("余额不足")

    def send(route, body):
        return routes16.submit(route, body, key)

    with launch21.exclusive(FOLDER), feather.endpoint(), feather.protocol(), glm.wire():
        journal = meter21.Journal(FOLDER / "study.sqlite", plan)
        with closing(journal.db) as db:
            meter = meter21.Meter(journal, plan, CAP, send)
            for i, (_, _, expected) in enumerate(original.CASES):
                retry = 0
                while True:
                    attempt = str(i) if retry == 0 else f"{i}/net/{retry}"
                    cached = db.execute(
                        "select reply from calls where k=?", (attempt,)
                    ).fetchone()
                    if cached and server.unpack(cached[0]).get("error") == "HTTP 429":
                        retry += 1
                        continue
                    try:
                        meter(attempt, glm.GLM, original.messages(i))
                        break
                    except ConnectionError as exc:
                        if str(exc) != "HTTP 429" or retry >= 3:
                            raise
                        retry += 1
                        time.sleep(65)
                blob = db.execute(
                    "select reply from calls where k=?", (attempt,)
                ).fetchone()[0]
                original.verify_call(server.unpack(blob), expected)
    return proof()


if __name__ == "__main__":
    print(run())
