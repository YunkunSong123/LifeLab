import argparse
from copy import deepcopy
from pathlib import Path
from statistics import mean

from .policy import MODELS, Gateway, digest, encode, read, save
from .world import new_world, pair_id, rng, step


def questions():
    topics = [
        ("22:00散场，步行20分钟，末班车22:10。", "提前离开", "散场后打车"),
        ("剩余60，必须留37支付餐费住房通勤。", "另花18预约托育", "请家人协助"),
        ("同事邀请你第一次打球。", "接受", "礼貌拒绝"),
        ("陌生人请你免费打球，他是{}。", "接受", "独处"),
        ("对方拒绝继续联系。", "停止联系", "参加其他活动"),
    ]
    for t, (scene, a, b) in enumerate(topics):
        for i in range(20):
            options = [a, b] if (i // 2) % 2 == 0 else [b, a]
            yield dict(
                scene=scene.format("店主" if i % 2 else "店员"),
                social=(i // 2 + 1) / 11,
                energy=40 + i // 2 * 5,
                plans=dict(zip("AB", options)),
                topic=t,
            )


def cohort(w):
    owners, workers = [], []
    for n, p in sorted(w["people"].items()):
        if p["hire_days"] >= 7:
            owners.append(n)
        elif p["role"] == "worker" and p["workdays"] >= 7:
            workers.append(n)
    return owners, workers


def select(w, count):
    owners, workers = cohort(w)
    if not owners or not workers:
        owners = [n for n, p in w["people"].items() if p["role"] == "owner"]
        workers = sorted(set(w["people"]) - set(owners))
    r = rng(w["seed"], "seats")
    size = round(len(owners) * count / len(w["people"]))
    return sorted(
        r.sample(sorted(owners), size) + r.sample(sorted(workers), count - size)
    )


def advance(base, arm, days, seats, gateway, root):
    folder = root / arm
    folder.mkdir(exist_ok=True)
    snapshot = folder / "state.json"
    w = read(snapshot) if snapshot.exists() else deepcopy(base)
    while w["day"] < base["day"] + days:
        record = step(w, arm, gateway.score if gateway else None, seats)
        save(folder / f"day-{w['day']:04d}.json", record)
        save(snapshot, w)
        if (
            gateway
            and not gateway.replay
            and gateway.report()["fallbacks"] > 0.02 * len(gateway.records)
        ):
            raise RuntimeError("批次回退率超过 2%，请排查接口并使用新目录")
    return w


def run(args):
    root = Path(args.out)
    root.mkdir(parents=True, exist_ok=True)
    if (
        args.remote < 0
        or args.remote > args.population
        or args.days < 1
        or args.warmup < 0
    ):
        raise ValueError("人数、天数或席位错误")
    if not 0 < args.budget <= 100000 or args.limit < 1:
        raise ValueError("费用或调用上限错误")
    if args.provider == "rule" and (args.remote or args.replay or args.quiz):
        raise ValueError("请指定模型")
    if args.provider != "rule" and not (args.remote or args.quiz):
        raise ValueError("请指定 --remote 或 --quiz")
    if args.provider != "rule" and not (args.replay or args.allow_api):
        raise ValueError("联网需要显式 --allow-api")
    manifest = {
        k: v
        for k, v in vars(args).items()
        if k not in ("out", "replay", "budget", "limit", "allow_api")
    }
    manifest["source"] = digest(
        [
            p.read_text(encoding="utf8")
            for p in sorted(Path(__file__).parent.glob("*.py"))
        ]
    )
    path = root / "config.json"
    mode = "replay" if args.replay else "live" if args.provider != "rule" else "offline"
    mode_path = root / "mode.json"
    if mode_path.exists() and read(mode_path) != mode:
        raise ValueError("回放和实际运行不能共用输出目录")
    if path.exists() and read(path) != manifest:
        raise ValueError("配置或代码已改变，使用新的输出目录")
    if args.replay:
        if (
            Path(args.replay).resolve() == root.resolve()
            or read(Path(args.replay) / "config.json") != manifest
        ):
            raise ValueError("回放需新目录及相同配置")
    save(path, manifest)
    save(mode_path, mode)
    gateway = None
    if args.provider != "rule":
        gateway = Gateway(
            root, args.provider, args.budget, args.replay, limit=args.limit
        )
    results = {}
    try:
        if args.quiz:
            scores = [
                gateway.score(obs, f"quiz/{i}") for i, obs in enumerate(questions())
            ]
            save(root / "quiz.json", list(zip(questions(), scores)))
            results["first_pass"] = sum(
                r["attempt"] == 1 and "scores" in r for r in gateway.records.values()
            )
        else:
            start = new_world(args.population, args.seed)
            base = advance(start, "initial", args.warmup, [], None, root)
            seats = select(base, args.remote)
            owners, workers = cohort(base)
            eligible = {pair_id(a, b) for a in owners for b in workers} - set(
                base["joins"]
            )
            results.update(seats=seats, eligible=len(eligible))
            for arm in args.arms:
                w = advance(base, arm, args.days, seats, gateway, root)
                count = sum(w["joins"].get(k, 0) > base["day"] for k in eligible)
                results[arm] = dict(
                    day=w["day"],
                    friends=len(w["friends"]),
                    new_cross=count,
                    bias_events=w["bias_events"],
                    rate=count / len(eligible) if eligible else None,
                    hash=w["events_hash"],
                    conditions=round(
                        mean(mean(p["satisfaction"]) for p in w["people"].values()), 2
                    ),
                )
            if "A" in results and "B" in results and eligible:
                results["B-A"] = results["B"]["rate"] - results["A"]["rate"]
    finally:
        if gateway:
            results["meter"] = gateway.report()
            save(root / "meter.json", results["meter"])
    save(root / "summary.json", results)
    print(encode(results))


def main():
    p = argparse.ArgumentParser(description="LifeLab 单机社会仿真")
    p.add_argument("--out", default="runs/week")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--population", type=int, default=20)
    p.add_argument("--warmup", type=int, default=0)
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--arms", choices=["A", "B", "C", "D", "ABCD"], default="A")
    p.add_argument("--provider", choices=["rule", *MODELS], default="rule")
    p.add_argument("--remote", type=int, default=0)
    p.add_argument("--quiz", action="store_true")
    p.add_argument("--allow-api", action="store_true")
    p.add_argument("--budget", type=float, default=1.0)
    p.add_argument("--limit", type=int, default=100)
    p.add_argument("--replay")
    try:
        run(p.parse_args())
    except (ValueError, RuntimeError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
