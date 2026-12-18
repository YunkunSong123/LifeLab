"""Unprompted social windows from independent, offline one-day branches."""

import json
import random
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from . import behavior30, crisis29, engine, launch30, policy, server, social30

SEED = 311218
DAYS = (8, 35, 60, 86)


class OfflineSession(crisis29.Session):
    def request(self, route, messages, budget):
        view, _, _ = self.context.validation
        self.context.validation_result = {
            "answerNumber": 1,
            "emptyFieldsOmitted": False,
        }
        code = next(k for k, v in view.mapping.items() if v == "pass")
        return policy.encode({"pick": code})


def cases(plan):
    rng = random.Random(SEED)
    used = {0, 1, 3, 5}  # Residents in the earlier probe.
    result = []
    with closing(behavior30.source()) as db, ThreadPoolExecutor(5) as pool:
        for day in DAYS:
            frame = db.execute(
                "SELECT model FROM frames WHERE id=1 AND day=?", (day - 1,)
            ).fetchone()
            if frame is None:
                raise ValueError(f"缺少第{day - 1}日快照")
            w = server.unpack(frame[0])
            w["cfg"].update(launch30.SETTINGS)
            session = OfflineSession(w, plan, pool, None)
            engine.advance(w, decisions=session)
            if w["day"] != day or any(
                row["status"] != "valid" for row in session.log.values()
            ):
                raise ValueError(f"第{day}日离线回放异常")

            adults = {
                p["id"]: social30.label(p)
                for p in w["people"]
                if p["alive"] and p["age"] >= 18 and not p.get("away")
            }
            roster = set(adults.values())
            eligible = []
            for i in sorted(adults.keys() - used):
                row = session.log.get(f"{w['seed']}/{day}/{i}/social")
                if not row:
                    continue
                actions = row["mapping"].values()
                if "mail" not in actions or not any(
                    pick.startswith(("meet", "friend")) for pick in actions
                ):
                    continue
                obs = json.loads(row["messages"][1]["content"])
                targets = obs["可选顶层字段及合法值"]["to"]
                if (
                    len(targets) != len(roster) - 1
                    or set(targets) != roster - {adults[i]}
                    or "本人本次意愿" in obs
                    or any(pick.startswith("accept:") for pick in actions)
                ):
                    raise ValueError(f"第{day}日居民{i}的名单或自由场景异常")
                eligible.append(
                    {
                        "person": i,
                        "day": day,
                        "slot": "social",
                        "mapping": row["mapping"],
                        "messages": row["messages"],
                        "task": "free",
                        "target": "",
                        "recipient": "",
                    }
                )
            selected = rng.sample(eligible, 3)
            used.update(case["person"] for case in selected)
            result.extend(selected)
    return result
