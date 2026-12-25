"""Independent final comparison on fresh letters. Both roles and amounts must be authorized."""

import sqlite3
from contextlib import closing
from types import SimpleNamespace

from . import launch29, limited34, policy, probe34, probe34b, unseen34

FOLDER = probe34.ROOT / "runs/probe34c"


def specification(plan):
    prior = launch29.read(probe34b.FOLDER / "manifest.json")
    if not (probe34b.FOLDER / "PAUSE").exists():
        raise ValueError("早期版本须先停止新请求")
    # Reserve all outstanding output allowances even if the long responses are pending.
    with closing(
        sqlite3.connect(
            (probe34b.FOLDER / "study.sqlite").as_uri() + "?mode=ro", uri=True
        )
    ) as db:
        total = db.execute("select sum(fee) from calls").fetchone()[0]
    if total > 0.90:
        raise ValueError("前测超过预留")
    cases = unseen34.cases(plan)
    if (
        policy.fingerprint(cases)
        != "3173fb3b639655b4f105b9df554725e55ffd9b87c499619c7747040853852d3c"
    ):
        raise ValueError("独立样本变更")
    cases.extend(dict(c, repeat=True) for c in prior["cases"])
    spec = probe34.build(
        plan,
        "probe34c",
        cases,
        ("previous", "limited"),
        3403,
        "首次验证12对未见过的信（前24题），新旧同稿、各5模型和双顺序。额外复查旧12对及61份原稿，不计入独立结果。每组分开记录误批和有效交易通过率，两项都优于原版才进入候选。两次顺序不是独立居民。选角色及最终确认只用256输出词元，写信不受影响。诊断异常另列，禁止默认授权。",
        ("probe34b", "scope34", "limited34", "probe34c", "unseen34", "scenes34"),
        prior["previous"],
    )
    if spec["parent"] != prior["parent"]:
        raise ValueError("父登记变化")
    spec["priorPaused"] = {"manifest": policy.fingerprint(prior), "reserve": 0.90}
    spec["limit"] = round(spec["limit"] - 0.90, 10)
    spec["jobs"] = [
        j
        for j in spec["jobs"]
        if not cases[j[1]].get("repeat")
        or j[2] == "limited"
        and (cases[j[1]]["task"] != "archive" or j[0] == cases[j[1]]["sourceModel"])
    ]
    return spec


def evaluate(case, job, fetch):
    # Keep the exact veto rules registered before the independent letters were opened.
    frozen = SimpleNamespace(
        OPTIONS=limited34.OPTIONS,
        request=limited34.request,
        confirmation=limited34.confirmation,
        CONFLICT=limited34.CONFLICT,
        conflict=limited34.trial_conflict,
    )
    return probe34b.evaluate(case, job, fetch, protocol=frozen)


if __name__ == "__main__":
    probe34.main(specification, FOLDER, evaluate)
