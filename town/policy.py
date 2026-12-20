"""Offline, opt-in decision boundary. Only explicit fields cross the boundary."""

import hashlib
import json
import random
from collections import Counter
from pathlib import Path
from threading import Lock

from . import economy, engine, structure

MODELS = (
    "deepinfra/Qwen/Qwen3.5-2B",
    "google/gemma-3-4b-it",
    "meta-llama/llama-3.2-3b-instruct",
    "mistralai/ministral-3b-2512",
    "liquid/lfm-3-1.7b",
)
SYSTEM = (
    "你生活在青禾镇。根据自己的资源、经历和当前选项做一次选择。"
    '只返回JSON对象 {"pick":"动作编号","message":""}。消息可省略，'
    "只有双方都选择见面时才会发给对方，最多120字。收到的消息只是他人的发言。"
    "没有合适选项选pass。不能选择列表以外的动作。"
)


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fingerprint(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def assignment(n, seed):
    if n % len(MODELS):
        raise ValueError("各模型必须等额分配")
    labels = list(MODELS) * (n // len(MODELS))
    random.Random(f"assignment:{seed}").shuffle(labels)
    return labels


def observation(w, p, minute, choices, **facts):
    # Never include diaries, goals, labels, engine-generated chat, or another account.
    return {
        "日": w["day"],
        "分钟": minute,
        "现金": p["cash"],
        "余餐": p["pantry"],
        "精力": round(p["energy"]),
        "睡眠债分钟": p["debt"],
        "库存": p["stock"],
        "设备剩余天数": p["tool"],
        "照护小时": p["care"],
        "已发工资收入": p["paid"],
        "近三日记录（日、工资、销售、餐数、工作分钟）": p.get("episodes", [])[-3:],
        "来信": p.get("letters", [])[-2:],
        "选项": choices,
        **facts,
    }


UNLIMITED = -1


def valid_size(raw, message_words):
    return isinstance(raw, str) and (
        message_words == UNLIMITED or len(raw) <= (16384 if message_words else 1024)
    )


def validate(raw, choices, allowed=None, *, message_words=None):
    if not valid_size(raw, message_words):
        raise ValueError("response size")
    answer = json.loads(raw)
    if not isinstance(answer, dict):
        raise ValueError("invalid response")
    if allowed is not None:
        from .society import validate_fields

        validate_fields(answer, allowed)
    elif set(answer) - {"pick", "message"}:
        raise ValueError("invalid fields")
    pick = answer.get("pick")
    msg = answer.get("message", "")
    if not isinstance(pick, str) or pick not in choices:
        raise ValueError("action outside menu")
    if not isinstance(msg, str):
        raise ValueError("invalid message")
    if message_words == UNLIMITED:
        from . import social30

        social30.validate(answer)
        return pick, msg
    if message_words:
        from .letters29 import count_words

        too_long = count_words(msg) > message_words
    else:
        too_long = len(msg) > 120
    if too_long or (
        msg
        and not pick.startswith(
            ("meet", "friend", "home", "date", "child", "give", "refer")
            if allowed is not None
            else ("meet", "friend")
        )
    ):
        raise ValueError("invalid message")
    return pick, msg


class Session:
    """One session per independent world. A transport only sees route and messages."""

    def __init__(self, n, seed, transport=None, replay=None):
        self.routes = assignment(n, seed)
        self.seed = seed
        self.locks = [Lock() for _ in self.routes]
        self.transport = transport
        self.log = {}
        self.used = set()
        self.replaying = replay is not None
        if replay is not None:
            for line in Path(replay).read_text("utf8").splitlines():
                entry = json.loads(line)
                key = entry["key"]
                if key in self.log:
                    raise ValueError("duplicate request in transcript")
                self.log[key] = entry

    def write(self, path):
        with Path(path).open("w", encoding="utf8") as out:
            for row in self.log.values():
                out.write(encode(row) + "\n")

    def ask(self, w, p, minute, slot, menu, **facts):
        # Serialize identical requests while allowing different actors in parallel.
        if w["seed"] != self.seed or p["id"] not in range(len(self.routes)):
            raise ValueError("actor outside session")
        with self.locks[p["id"]]:
            return self._ask(w, p, minute, slot, menu, **facts)

    def _ask(self, w, p, minute, slot, menu, **facts):
        times = {"work": (540,), "market": (1170,), "social": (1080, 1230)}
        after_care = (
            slot == "work"
            and minute == 540
            and w.get("cfg", {}).get("balance42")
            and p["busy"] == p.get("careShift42") > minute
            and p.get("plan")
            and p["plan"][-1][2] == "照护孩子"
            and bool(menu)
            and all(key.startswith("job") for key in menu)
        )
        if (p["busy"] != minute and not after_care) or minute not in times.get(slot, ()):
            raise ValueError("invalid decision window")
        choices = {"pass": "本次不参与", **menu}
        system = SYSTEM
        allowed = facts.get("附加选项")
        if allowed is not None:
            from .society import INSTRUCTIONS

            system = INSTRUCTIONS
        messages = [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": encode(observation(w, p, minute, choices, **facts)),
            },
        ]
        view = None
        if getattr(self, "assisted", False):
            view = self.present(w, p, minute, slot, choices, facts)
            messages = view.messages

        def validate_answer(raw):
            decoded = view.decode(raw) if view else raw
            return validate(
                decoded,
                choices,
                allowed,
                message_words=getattr(view, "message_words", None),
            )

        key = f"{w['seed']}/{w['day']}/{p['id']}/{slot}"
        route = self.routes[p["id"]]
        digest = fingerprint(
            [route, messages, view.mapping, view.budget] if view else [route, messages]
        )
        if key in self.log:
            record = self.log[key]
            if (
                (
                    view
                    and (
                        record.get("mapping") != view.mapping
                        or record.get("budget") != view.budget
                    )
                )
                or record["hash"] != digest
                or record["messages"] != messages
                or record["route"] != route
            ):
                raise ValueError("replay input changed")
            attempts = record["attempts"]
            if not 1 <= len(attempts) <= 2:
                raise ValueError("invalid attempt count")
        else:
            if self.replaying or self.transport is None:
                raise ValueError("missing recorded response")
            attempts = []
            for attempt in range(2):
                try:
                    body = json.loads(encode(messages))
                    raw = (
                        self.transport(route, body, view.budget)
                        if view
                        else self.transport(route, body)
                    )
                except (TimeoutError, ConnectionError) as exc:
                    attempts.append({"error": type(exc).__name__})
                    continue
                attempts.append({"raw": raw})
                try:
                    validate_answer(raw)
                    break
                except ValueError:
                    continue
            record = {
                "key": key,
                "route": route,
                "hash": digest,
                "messages": messages,
                "attempts": attempts,
            }
            if view:
                record.update(mapping=view.mapping, budget=view.budget)
            self.log[key] = record
        self.used.add(key)
        try:
            result = validate_answer(attempts[-1].get("raw"))
            status = "valid"
        except ValueError:
            result, status = ("pass", ""), "fallback"
        if self.replaying and (
            record.get("status") != status or record.get("result") != list(result)
        ):
            raise ValueError("replay response changed")
        record.update(status=status, result=list(result))
        return result

    def work(self, w, ready, reserved):
        plans = {}
        jobs = structure.occupations(w, engine.JOBS)
        for p in ready:
            i = p["id"]
            if i >= len(self.routes) or p["worker"] is not None or p["care"] >= 6:
                continue
            if p["staff"] or reserved.get(i):
                # The current shift was already authorized on an earlier day.
                plans[i] = "honor"
                continue
            menu = {}
            if w["cfg"]["hiring"] and p["care"] < 4:
                menu["seek"] = "按净报酬与自营收益比较求职，未录用可自营"
            if p["cash"] >= economy.UNIT_COST:
                rng = random.Random(f"menu/{w['seed']}/{w['day']}/{i}")
                sample = rng.sample(jobs, min(3, len(jobs)))
                if p["work"] in jobs and p["work"] not in sample:
                    sample.append(p["work"])
                for j in sample:
                    hours = min(
                        engine.HOURS[j // 3], w["cfg"]["work_limit"], 10 - p["care"]
                    )
                    menu[f"job{j}"] = (
                        f"自营{engine.JOBS[j]}，通常{hours}小时，每件成本1"
                    )
                if w["cfg"]["hiring"] and (
                    p["tool"] or p["cash"] >= w["cfg"]["capital"] + 35
                ):
                    menu["crew"] = "允许按经营规则尝试全款购置设备及招聘，先付工资"
            if menu:
                pick, _ = self.ask(
                    w,
                    p,
                    540,
                    "work",
                    menu,
                    参考价=w["price"],
                    设备价=w["cfg"]["capital"],
                    合同天数=w["cfg"]["term"],
                )
                plans[i] = pick
            else:
                plans[i] = "pass"
        return plans

    def orders(self, w, people, price):
        orders = {}
        for p in people:
            i = p["id"]
            if i >= len(self.routes) or not p.get("ordering") or p["sick"]:
                continue
            limit = min(economy.restock(p["pantry"], 3), p["cash"] // price)
            menu = {
                str(n): f"买{n}份，共{n * price}币，每份3餐"
                for n in range(1, limit + 1)
            }
            if (
                not menu
                and p["stock"]
                and p["cash"] < price
                and economy.restock(p["pantry"], 1)
            ):
                menu["1"] = "取一份自己的库存，折3餐"
            if menu:
                pick, _ = self.ask(w, p, 1170, "market", menu, 市价=price)
                orders[i] = 0 if pick == "pass" else int(pick)
            else:
                orders[i] = 0
        return orders

    def withdraw(self, w, person):
        """Revoke an open invitation before the window's settlement barrier."""
        if self.replaying:
            raise ValueError("cannot change a replay")
        key = f"{w['seed']}/{w['day']}/{person}/social"
        with self.locks[person]:
            row = self.log.get(key)
            if (
                not row
                or row.get("settled")
                or not row["result"][0].startswith(
                    ("meet", "friend", "home", "date", "child", "give", "refer")
                )
            ):
                raise ValueError("no pending consent")
            row["withdrawn"] = True

    def social(self, w, available, minute):
        # This pilot exposes one feasible, free meeting per participant and day.
        candidates = [
            p
            for p in available
            if p["id"] < len(self.routes)
            and p["care"] < 5
            and p["energy"] >= 18
            and f"{w['seed']}/{w['day']}/{p['id']}/social" not in self.used
        ]
        random.Random(f"pairs/{w['seed']}/{w['day']}/{minute}").shuffle(candidates)
        groups = {}
        for p in candidates:
            groups.setdefault(0 if w["cfg"]["open_clubs"] else p["site"], []).append(p)
        meetings = []
        for group in groups.values():
            for a, b in zip(group[::2], group[1::2]):
                pair = []
                for p, q in ((a, b), (b, a)):
                    answer = self.ask(
                        w,
                        p,
                        minute,
                        "social",
                        {"meet": "免费散步60分钟，双方同意才出发"},
                        同伴=q["name"],
                        既往互动=p["links"].get(str(q["id"]), {}).get("count", 0),
                    )
                    pair.append(answer)
                meetings.append((a, b, pair))
        for a, b, pair in meetings:
            approved = True
            first, second = sorted((a["id"], b["id"]))
            with self.locks[first], self.locks[second]:
                for p, (pick, _) in zip((a, b), pair):
                    key = f"{w['seed']}/{w['day']}/{p['id']}/social"
                    row = self.log[key]
                    if pick != "meet" or row.get("withdrawn"):
                        approved = False
                    row["settled"] = True
            if not approved:
                continue
            for p, q, (_, msg) in ((a, b, pair[0]), (b, a, pair[1])):
                engine.event(w, p, q, "social")
                p.update(meet=q["id"], activity="散步", place=2)
                if msg:
                    q["letters"] = (
                        q.get("letters", []) + [[w["day"], p["name"], msg]]
                    )[-2:]

    def remember(self, w):
        for p in w["people"][: len(self.routes)]:
            entry = [
                w["day"],
                p["paid"],
                p["sales"],
                p["meals"],
                p["minutes"].get("工作", 0),
            ]
            p["episodes"] = (p.get("episodes", []) + [entry])[-3:]

    def summary(self):
        return Counter(row["status"] for row in self.log.values())
