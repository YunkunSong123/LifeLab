"""Offline comparison of the same fixed choices with and without personal feedback."""

import json
import tempfile
from collections import Counter
from pathlib import Path
from statistics import mean

from . import engine
from .cognition17 import AgentSession
from .demo17 import first_visible
from .measure17 import Observer
from .policy import fingerprint


def check(size=100, days=7, seed=170715):
    world = engine.create(size, seed)
    control = engine.create(size, seed)
    session = AgentSession(size, seed, first_visible)
    baseline = AgentSession(size, seed, first_visible, feedback=False)
    observer = Observer()
    for _ in range(days):
        engine.advance(world, decisions=session)
        engine.advance(control, decisions=baseline)
        observer.collect(world, session)
        if (
            world["ledger"] != control["ledger"]
            or world["evidence"] != control["evidence"]
        ):
            raise ValueError("同一选择产生不同结算")
    if session.used != baseline.used or session.summary().get("fallback"):
        raise ValueError("决策窗口或回退异常")

    extra = []
    examples = {}
    shown = 0
    for key, record in session.log.items():
        _, day, actor, slot = key.split("/")
        previous = session.playback_context(key)["模型所见"].get("上次同类选择与结算")
        if previous:
            source = f"{seed}/{previous['日']}/{actor}/{slot}"
            if previous["日"] >= int(day) or previous != session.log[source]["receipt"]:
                raise ValueError("回执日期或身份不符")
            shown += 1
            if slot not in examples:
                examples[slot] = {
                    "本次日": int(day),
                    "上次同类选择与结算": previous,
                    "本次日终回执": record["receipt"],
                }
        extra.append(
            len(record["messages"][1]["content"])
            - len(baseline.log[key]["messages"][1]["content"])
        )
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "events.jsonl"
        session.write(path)
        replay = AgentSession(size, seed, replay=path)
        other = engine.create(size, seed)
        for _ in range(days):
            engine.advance(other, decisions=replay)
        if world != other or replay.used != session.used:
            raise ValueError("原始状态或回执无法重放")
    digest = fingerprint(world)
    for person in world["people"]:
        person.pop("dailyRest", None)
        person.pop("lastSettlement", None)
    if world != control:
        raise ValueError("除反馈记忆外的社会状态发生变化")
    counts = Counter()
    for values in observer.outcomes.values():
        counts.update(values)
    return {
        "模式": "离线固定选择打乱菜单首项，仅核对结算和反馈，不评价模型学习",
        "居民数": size,
        "天数": days,
        "种子": seed,
        "决策窗口": len(session.log),
        "日终回执": sum("receipt" in record for record in session.log.values()),
        "看到本人上次同类回执的窗口": shown,
        "平均新增字符": round(mean(extra), 1),
        "最多新增字符": max(extra),
        "实际结算统计": dict(counts),
        "逐日账本与行为一致": True,
        "除反馈记忆外终态一致": True,
        "重放一致": True,
        "终态摘要": digest,
        "外部请求": 0,
        "示例": examples,
    }


if __name__ == "__main__":
    result = check()
    out = Path(__file__).resolve().parents[1] / "output" / "feedback20.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf8")
    print(out)
