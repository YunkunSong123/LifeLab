"""Offline estimates. Edit a copy of api8b.json for updated per-million rates."""
import argparse
import json
import math
from pathlib import Path


def estimate(plan, tokens, thinking, direct, retry, rps):
    models = plan["models"]
    if len(set(model["model"] for model in models)) != 5 or len(models) != 5:
        raise ValueError("需要五个不同的模型 ID")
    if not 0 <= retry <= 1 or rps <= 0 or min(tokens, thinking, direct) < 0:
        raise ValueError("重试比例须在 0 到 1 之间，吞吐须为正，词元数不能为负")
    residents = plan["worlds"] * plan["residents_per_model"]
    windows = plan["windows"]
    counts = {
        "准入": plan["screen_per_model"],
        "短试": plan["pilot_days"] * plan["residents_per_model"] * windows,
        "日常": residents * plan["days"] * windows,
        "隔离测量": residents * sum(plan["isolated_per_resident"].values()),
    }
    calls = math.ceil(sum(counts.values()) * (1 + retry) - 1e-8)
    rate = plan["exchange_assumption"]
    fees = {}
    router = 0
    for m in models:
        out = thinking if m["thinking"] else direct
        cost = calls * (m["input"] * tokens + m["output"] * out) / 1_000_000
        if m["currency"] == "USD":
            cost *= rate
        elif m["currency"] != "CNY":
            raise ValueError("未知币种")
        if m["service"] == "OpenRouter":
            router += cost
        fees[m["model"]] = cost
    card = max(plan["minimum_usd"] * rate, router * plan["card_fee"]) if router else 0
    return counts, calls * len(models), fees, card, calls * len(models) / rps / 3600


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("api8b.json"))
    parser.add_argument("--input", type=int, default=800)
    parser.add_argument("--thinking", type=int, default=384, help="含推理开销的总输出")
    parser.add_argument("--direct", type=int, default=128)
    parser.add_argument("--retry", type=float, default=0.10)
    parser.add_argument("--rps", type=float, default=5, help="全系统实测的每秒请求尝试数，含等待")
    args = parser.parse_args()
    config = json.loads(args.config.read_text("utf8"))
    counts, calls, fees, card, hours = estimate(
        config, args.input, args.thinking, args.direct, args.retry, args.rps
    )
    print("每款逻辑请求", counts)
    for name, fee in fees.items():
        print(name, f"{fee:.2f} 元")
    print(f"一次充值手续费约 {card:.2f} 元，合计 {sum(fees.values()) + card:.2f} 元")
    print(f"预计请求 {calls:,} 次，{hours:.2f} 小时，连续 {hours/24:.2f} 天。仅为假设估算。")