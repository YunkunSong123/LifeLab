"""Offline exercise of the real clock, markets, consent, memory and transcript replay."""

import argparse
import json
import tempfile
from collections import Counter
from pathlib import Path
from statistics import mean

from . import engine
from .cognition17 import AgentSession
from .measure17 import Observer
from .policy import encode, fingerprint


def first_visible(route, messages, budget):
    # Randomized menu makes a position-only mock useful for settlement testing.
    data = json.loads(messages[1]["content"])
    pick = data["选项"][0]["编号"]
    return encode({"pick": pick})


def check(days=7, size=100, seed=170715, examples=None):
    world = engine.create(size, seed)
    session = AgentSession(size, seed, first_visible)
    observer = Observer()
    counts = Counter()
    for _ in range(days):
        engine.advance(world, decisions=session)
        observer.collect(world, session)
        counts.update(world["actions"])
    if session.summary().get("fallback") or len(session.log) > 3 * size * days:
        raise ValueError("非法作答或超出窗口")
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "events.jsonl"
        session.write(path)
        replay = AgentSession(size, seed, replay=path)
        other = engine.create(size, seed)
        for _ in range(days):
            engine.advance(other, decisions=replay)
        if other != world or replay.used != set(session.log):
            raise ValueError("记录重放不一致")
    if examples is not None:
        for key in session.log:
            slot = key.split("/")[-1]
            if slot not in examples and key.split("/")[1] == str(days):
                examples[slot] = session.playback_context(key)
    lengths = [
        sum(len(m["content"]) for m in row["messages"]) for row in session.log.values()
    ]
    return {
        "模式": "离线模拟，选择打乱后的首项，不代表真实模型",
        "居民数": size,
        "天数": days,
        "随机种子": seed,
        "路由人数": dict(Counter(session.routes)),
        "各类决策": dict(counts),
        "决策窗口": len(session.log),
        "失效回退": session.summary().get("fallback", 0),
        "预算分布": dict(Counter(row["budget"] for row in session.log.values())),
        "每次消息平均字符数": round(mean(lengths)),
        "最长消息字符数": max(lengths),
        "终态摘要": fingerprint(world),
        "完整状态重放一致": True,
        "外部请求": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--size", type=int, default=100)
    args = parser.parse_args()
    print(json.dumps(check(args.days, args.size), ensure_ascii=False, indent=2))
