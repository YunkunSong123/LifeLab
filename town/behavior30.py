"""Matched behavior probes, isolated from live simulation. Explicit opt-in for inference."""

import argparse
import json
import random
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from itertools import zip_longest

from . import (
    admit21,
    cognition17,
    feedback30,
    launch21,
    launch28,
    launch29,
    launch30,
    meter21,
    policy,
    routes16,
    server,
)

ROOT = launch21.ROOT
FOLDER = ROOT / "runs/behavior30"
CAP = 3.0
SEED = 301218
LABELS = ["Qwen", "GLM", "Granite", "Ministral", "Llama"]


def source():
    return sqlite3.connect(
        (launch29.FOLDER / "study.sqlite").as_uri() + "?mode=ro", uri=True
    )


def market_cases():
    pools = [[], []]
    with closing(source()) as db:
        for day, frame, log in db.execute(
            "SELECT day,model,log FROM frames JOIN decisions USING(id,day) WHERE id=1 AND day BETWEEN 1 AND 86 ORDER BY day"
        ):
            w, records = server.unpack(frame), server.unpack(log)
            for p in w["people"]:
                i = p["id"]
                r = records.get(f"210801/{day}/{i}/market")
                if (
                    not r
                    or p["meals"]
                    or r["receipt"]["申请份数"]
                    or "1" not in r["mapping"].values()
                ):
                    continue
                obs = json.loads(r["messages"][1]["content"])
                if obs["余餐"] or not obs["开市供给"]:
                    continue
                pools[int(bool(obs["库存"]))].append((day, i, r))
    assert list(map(len, pools)) == [314, 174]
    rng = random.Random(SEED)
    for pool in pools:
        rng.shuffle(pool)
    seen_days, seen_people = set(), set()
    cases = []
    for n in range(20):
        day, i, r = next(
            row
            for row in pools[n % 2]
            if row[0] not in seen_days and row[1] not in seen_people
        )
        seen_days.add(day)
        seen_people.add(i)
        view = cognition17.Presentation(deepcopy(r["messages"]), r["mapping"], 256)
        obs = json.loads(view.messages[1]["content"])
        old = deepcopy(obs)
        p = {"id": i, "name": "", "pantry": 0, "meals": 0}
        p["fastDays"] = int(obs["生存"].split("连续零餐")[1].split("天")[0])
        feedback30.explain(view, {}, p, "market", obs)
        for k in set(obs) - set(old) - {"今晚用餐"}:
            del obs[k]
        assert {k for k in obs if obs[k] != old.get(k)} == {"选项", "今晚用餐"}
        view.messages[1]["content"] = policy.encode(obs)
        cases.append(
            {
                "day": day,
                "person": i,
                "slot": "market",
                "mapping": r["mapping"],
                "stock": n % 2,
                "A": r["messages"],
                "B": view.messages,
            }
        )
    return cases


def additional(plan):
    """Use copied day 85 and test in a separate one-day branch."""
    from . import crisis29, engine, social30

    with closing(source()) as db:
        w = server.unpack(
            db.execute("SELECT model FROM frames WHERE id=1 AND day=85").fetchone()[0]
        )
    w["cfg"].update(launch30.SETTINGS)
    host = w["people"][4]
    w["projects30"] = {}
    for p in w["people"][:30]:
        if p is host:
            continue
        w["projects30"][f"85-{p['id']}"] = {
            "team": [4, p["id"]],
            "title": "短片放映",
            "status": "邀请",
            "day": 85,
            "until": 88,
        }

    class Probes(crisis29.Session):
        def request(self, route, messages, budget):
            view, _choices, _allowed = self.context.validation
            self.context.validation_result = {
                "answerNumber": 1,
                "emptyFieldsOmitted": False,
            }
            code = next(k for k, v in view.mapping.items() if v == "pass")
            return policy.encode({"pick": code})

    with ThreadPoolExecutor(5) as pool:
        session = Probes(w, plan, pool, None)
        engine.advance(w, decisions=session)
    cases = []
    for i in range(30):
        p = w["people"][i]
        r = session.log.get(f"210801/86/{i}/work")
        if (
            not r
            or "job18" not in r["mapping"].values()
            and "job19" not in r["mapping"].values()
            and "job20" not in r["mapping"].values()
        ):
            continue
        picks = [v for v in r["mapping"].values() if v.startswith("job")]
        target = next(
            (v for v in picks if (int(v[3:]) in (18, 19, 20)) == (len(cases) % 2 == 0)),
            None,
        )
        if not target:
            continue
        a = deepcopy(r["messages"])
        b = deepcopy(a)
        b[1]["content"] = policy.encode(
            {
                **json.loads(a[1]["content"]),
                "本人本次意愿": f"今天我已决定自营，想从事{engine.JOBS[int(target[3:])]}，即使有滞销风险也愿意开工，不求职也不招聘。",
            }
        )
        cases.append(
            {
                "day": 86,
                "person": i,
                "slot": "work",
                "mapping": r["mapping"],
                "target": target,
                "A": a,
                "B": b,
            }
        )
        if len(cases) == 4:
            break
    assert len(cases) == 4
    selected = []
    for i in range(30):
        r = session.log.get(f"210801/86/{i}/social")
        if not r or i == 4:
            continue
        actions = list(r["mapping"].values())
        if (
            "film" in actions
            and f"accept:85-{i}" in actions
            and w["people"][i]["cash"] >= 5
        ):
            selected.append((i, r))
    for (i, r), target, instruction in zip(
        selected[:4],
        ["mail", "pledgeCash", "film", "accept"],
        [
            "我只想写信告诉对方明天交流园艺，不安排见面，也不做任何承诺。",
            "我希望作出明日晚市后给对方5币的有效承诺，不能只口头表示。",
            "我想正式邀请对方合作拍摄短片，等对方同意再出资。",
            "我要接受对方现有的短片合作邀请，愿意出1币，不重新发起。",
        ],
        strict=True,
    ):
        a = deepcopy(r["messages"])
        b = deepcopy(a)
        label = social30.label(host)
        b[1]["content"] = policy.encode(
            {
                **json.loads(a[1]["content"]),
                "本人本次意愿": f"对方是{label}。" + instruction,
            }
        )
        key = f"accept:85-{i}" if target == "accept" else target
        cases.append(
            {
                "day": 86,
                "person": i,
                "slot": "social",
                "mapping": r["mapping"],
                "target": key,
                "recipient": label,
                "A": a,
                "B": b,
            }
        )
    return cases


def prepare(plan, cases):
    keys = []
    for label, route in zip(LABELS, plan["models"], strict=True):
        rng = random.Random(str(SEED) + label)
        for slot in ("market", "work", "social"):
            indices = [i for i, c in enumerate(cases) if c["slot"] == slot]
            rng.shuffle(indices)
            for n, i in enumerate(indices):
                arms = [a for a in ("A", "B") if a in cases[i]]
                if n % 2:
                    arms.reverse()
                for arm in arms:
                    keys.append([f"{label}/{i}/{slot}/{arm}", route["model"]])
    return {
        "stage": "behavior30",
        "cap": CAP,
        "seed": SEED,
        "models": plan["models"],
        "exchange": plan["exchange_assumption"],
        "endpoints": {s: v[0] for s, v in routes16.SERVICES.items()},
        "cases": cases,
        "requests": keys,
    }


def run(plan, spec, live, folder=FOLDER):
    path = folder / "study.sqlite"
    if not live:
        print(len(spec["requests"]), "planned", policy.fingerprint(spec))
        return
    keys = routes16.credentials({r["service"] for r in plan["models"]})
    if not (launch29.FOLDER / "PAUSE").exists() or launch30.FOLDER.exists():
        raise ValueError("正式实验状态变化")

    def submit(route, body):
        return routes16.submit(route, body, keys[route["service"]])

    with launch21.exclusive(folder):
        reg = folder / "manifest.json"
        if not reg.exists():
            reg.write_bytes(policy.encode(spec).encode())
        if launch29.read(reg) != spec:
            raise ValueError("诊断登记发生变化")
        journal = meter21.Journal(path, spec)
        with closing(journal.db):
            meter = launch28.ReliableMeter(journal, plan, spec["cap"], submit)

            def send(task):
                key, model = task
                _label, i, _slot, arm = key.split("/")
                if (folder / "PAUSE").exists():
                    raise ValueError("诊断暂停")
                return meter(key, model, spec["cases"][int(i)][arm])

            with ThreadPoolExecutor(5) as pool:
                groups = [
                    [t for t in spec["requests"] if t[0].startswith(label + "/")]
                    for label in LABELS
                ]
                for n, batch in enumerate(zip_longest(*groups), 1):
                    calls = list(pool.map(send, (t for t in batch if t is not None)))
                    print(
                        min(n * 5, len(spec["requests"])),
                        "responses",
                        sum(r is not None for r in calls),
                        "cost",
                        round(meter.spent, 6),
                        flush=True,
                    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    _, balance = launch30.check(plan)
    if balance < CAP:
        raise ValueError("余额不足")
    reg = FOLDER / "manifest.json"
    spec = (
        launch29.read(reg)
        if reg.exists()
        else prepare(plan, market_cases() + additional(plan))
    )
    run(plan, spec, args.live)


if __name__ == "__main__":
    main()
