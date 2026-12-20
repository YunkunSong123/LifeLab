"""Decode a single copied goal row only within its original social action menu."""

from contextlib import contextmanager
from contextvars import ContextVar
from unittest.mock import patch

from .. import choice31, decision31, label32, policy


def canonical_goal(raw, book):
    answer = choice31.parse(raw)
    selected = answer.get("goal")
    if not isinstance(selected, list) or len(selected) != 1:
        return raw
    item = selected[0]
    if not isinstance(item, dict) or set(item) != {"编号", "选项"}:
        return raw
    code = item["编号"]
    if type(code) not in (str, int) or type(item["选项"]) is not str:
        return raw
    if str(code) not in book or book[str(code)] != item["选项"]:
        return raw
    answer["goal"] = str(code)
    return policy.encode(answer)


@contextmanager
def protocol(first_day):
    # The decoder also runs during independent log replay. Bind the world and
    # date in both paths without changing the stored wire answer or its prompt.
    active = ContextVar("goal49g", default=False)
    request = decision31.Session.request
    replay = decision31.replay
    normalize = label32.normalize

    @contextmanager
    def window(key):
        seed, day, _, slot = key.split("/")
        token = active.set(slot == "social" and int(day) >= first_day[seed])
        try:
            yield
        finally:
            active.reset(token)

    def request_bound(session, route, messages, budget):
        with window(session.context.key):
            return request(session, route, messages, budget)

    def replay_bound(row):
        with window(row["key"]):
            return replay(row)

    def action(menu, raw, *, effects=None):
        raw = normalize(menu, raw, effects=effects)
        book = menu.get("codes44", {}).get("goal")
        if active.get() and book:
            return canonical_goal(raw, book)
        return raw

    with (
        patch.object(decision31.Session, "request", request_bound),
        patch.object(decision31, "replay", replay_bound),
        patch.object(label32, "normalize", action),
    ):
        yield
