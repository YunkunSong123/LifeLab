"""Install balanced menus at the wire boundary, keeping all settlement aliases intact."""

import json
from contextlib import contextmanager
from copy import deepcopy
from unittest.mock import patch

from .. import menu41, meter21, policy, replay35
from ..v45 import choice, layout
from .balance import allocate


class PlanningPool:
    """BatchController collects a simultaneous batch before it submits worker tasks."""

    def __init__(self, pool, session, world):
        self.pool = pool
        self.session = session
        self.world = world

    def map(self, resolve, tasks):
        # Plan the whole batch in canonical order, independent of completion times.
        tasks = list(tasks)
        for actor, _, slot, menu, facts in sorted(tasks, key=lambda task: task[0]):
            if slot not in ("work", "market"):
                continue
            key = f"{self.world['seed']}/{self.world['day']}/{actor}/{slot}"
            model = self.session.routes[actor]
            fields = facts.get("附加选项", {})
            planned = {}
            if slot == "work":
                planned["work"] = allocate(self.session.counts, key, model, "work", ["pass", *menu])
            if "leisure" in fields:
                planned["leisure"] = allocate(
                    self.session.counts, key, model, "leisure", fields["leisure"]
                )
            if key in self.session.orders:
                raise ValueError("重复安排同一决策窗口")
            self.session.orders[key] = planned
        return self.pool.map(resolve, tasks)


def arrange(obs, work_codes, leisure_codes, planned):
    """Reorder entire rows and return the exact semantic ID and visible code in rank order."""
    fields = obs["可选顶层字段及合法值"]
    if ("work" in planned) != ("今晚用餐" not in obs) or ("leisure" in planned) != (
        "leisure" in fields
    ):
        raise ValueError("排程与实际展示的菜单不一致")
    shown = {}
    for kind, order in planned.items():
        if kind == "work":
            rows, book, field = obs["选项"], work_codes, "pick"
        elif kind == "leisure":
            # 0.45b labels the uncommon evening leisure rows with 编号.
            rows, book = fields["leisure"], leisure_codes
            field = "leisure" if "work" in planned else "编号"
        else:
            raise ValueError("未知的菜单类型")
        by_item = {book[row[field]]: row for row in rows}
        if len(by_item) != len(rows) or sorted(by_item) != sorted(order) or len(book) != len(rows):
            raise ValueError("排列改变了可选内容或编号")
        if kind == "leisure" and any(item != row["活动"] for item, row in by_item.items()):
            raise ValueError("休闲名称与编号不符")
        rows[:] = [by_item[item] for item in order]
        shown[kind] = [[item, by_item[item][field]] for item in order]
    return shown


def ids(presentation):
    return {kind: [item for item, _ in rows] for kind, rows in presentation.items()}


def persist(meter, key, model, digest, presentation):
    """Commit before dispatch. Transport retries refer to this same key via /net/N."""
    record = (model, digest, policy.encode(presentation))
    with meter.lock, meter.db:
        meter.db.execute("INSERT OR IGNORE INTO positions48 VALUES(?,?,?,?)", (key, *record))
        existing = meter.db.execute(
            "SELECT model,messagesHash,presentation FROM positions48 WHERE k=?", (key,)
        ).fetchone()
        if existing != record:
            raise ValueError("恢复时模型、题面或顺序发生变化 " + key)


class BalancedSession(choice.SplitSession):
    def __init__(self, world, plan, pool, send):
        self.transport48 = send
        self.orders = {}
        self.counts = deepcopy(world.get("exposures48", {}))
        if pool is not None:
            pool = PlanningPool(pool, self, world)
        if isinstance(send, meter21.Meter):
            with send.lock, send.db:
                send.db.execute(
                    "CREATE TABLE IF NOT EXISTS positions48("
                    "k TEXT PRIMARY KEY, model TEXT, messagesHash TEXT, presentation TEXT)"
                )
        super().__init__(world, plan, pool, self.send_ordered)

    def send_ordered(self, key, model, messages):
        parts = key.split("/")
        send = self.transport48
        if len(parts) != 5 or parts[3] not in ("work", "market"):
            return send(key, model, messages)
        base = self.context.key
        trace = self.context.menu41
        if parts[3] == "market" and not trace["codes"]:
            return send(key, model, messages)

        planned = self.orders[base]
        obs = json.loads(messages[1]["content"])
        view = self.context.validation[0]
        shown = arrange(obs, view.mapping, trace["codes"], planned)
        if trace.setdefault("position48", shown) != shown:
            raise ValueError("同一题重答时顺序发生变化")
        choice.encode_observation(messages, obs)
        digest = policy.fingerprint(messages)
        if isinstance(send, meter21.Meter):
            persist(send, key, model, digest, shown)
        return send(key, model, messages)

    def close_day(self, world):
        super().close_day(world)
        actual = {
            key: ids(row["menu41"].get("position48", {}))
            for key, row in self.log.items()
            if "menu41" in row
        }
        if actual != self.orders:
            raise ValueError("计划展示的菜单和实际展示不符")
        world["exposures48"] = self.counts

    def playback_context(self, key):
        with layout.protocol():
            result = super().playback_context(key)
        row = self.log[key]
        trace = row.get("menu41", {})
        if "position48" in trace:
            shown = arrange(
                result["模型所见"], row["mapping"], trace["codes"], ids(trace["position48"])
            )
            if shown != trace["position48"]:
                raise ValueError("回看菜单与展示记录不符")
        return result


@contextmanager
def protocol():
    replay_window = replay35.replay_window

    def replay_ordered(session, key, row, event):
        # Window replay receives only the closing state and a copy of calls.
        # Validate the logged order against the actual payload. Full-day replay
        # independently regenerates the order from yesterday's counts.
        session.orders[key] = ids(row.get("menu41", {}).get("position48", {}))
        replay_window(session, key, row, event)

    with (
        layout.protocol(),
        patch.object(menu41, "MenuSession", BalancedSession),
        patch.object(replay35, "replay_window", replay_ordered),
        menu41.menu_rules(),
    ):
        yield
