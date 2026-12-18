"""Read seven days of actual target opportunities only when a window was lost."""

import json
import sqlite3
from collections import Counter
from contextlib import closing

from . import audit30, confirm33, launch21, server

RATE_PERCENT = 5
ACTOR_LIMIT = 3


def check_frequency(db, arm, day, counts, log):
    """A rare failed social target can warn. All other stop criteria stay strict."""
    today = counts.get("技术未执行窗口", 0)
    if not today:
        return []
    if today >= audit30.DAILY_LIMIT:
        raise ValueError("当日多次技术未执行，保留日初存档待核对")

    current = Counter(
        row["route"] for row in log.values() if confirm33.missed_fields(row)
    )
    if sum(current.values()) != today or any(
        counts.get("技术未执行窗口/" + model) != number
        for model, number in current.items()
    ):
        raise ValueError("技术未执行计数与日志不符")

    missed = Counter()
    targets = Counter()
    other = Counter()
    per_actor = Counter()

    def observe(rows):
        for key, row in rows.items():
            model = row["route"]
            if model not in current:
                continue
            has_target = key.endswith("/social") and any(
                step["phase"] == "target" for step in row.get("phases31", ())
            )
            targets[model] += int(has_target)
            if not confirm33.missed_fields(row):
                continue
            missed[model] += 1
            if has_target and confirm33.missed_fields(row) == ["target"]:
                per_actor[model, key.split("/")[-2]] += 1
            else:
                other[model] += 1

    for (blob,) in db.execute(
        "SELECT log FROM decisions WHERE id=? AND day>? AND day<? AND day>0",
        (arm, day - audit30.RATE_DAYS, day),
    ):
        observe(server.unpack(blob))
    observe(log)
    warnings = []
    for model in sorted(current):
        losses = missed[model]
        if losses < audit30.MODEL_LIMIT:
            continue
        if other[model]:
            raise ValueError(f"近7日同一模型多次技术未执行 {model} {losses}")
        if any(
            route == model and number >= ACTOR_LIMIT
            for (route, _), number in per_actor.items()
        ):
            raise ValueError(f"近7日同一居民多次社交对象未执行 {model}")
        if losses * 100 >= RATE_PERCENT * targets[model]:
            raise ValueError(
                f"近7日社交对象未执行比例过高 {model} {losses}/{targets[model]}"
            )
        warnings.append(
            {
                "world": arm,
                "day": day,
                "model": model,
                "missed": losses,
                "targets": targets[model],
            }
        )
    return warnings


def main():
    import argparse

    from .contact39 import STAGES

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "stage",
        choices=("formal32", *STAGES),
        nargs="?",
        default="formal32",
    )
    path = launch21.ROOT / "runs" / parser.parse_args().stage / "study.sqlite"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        counts, errors = audit30.inspect(db)
        alerts = []
        for arm, day, frame, log in db.execute(
            "SELECT id,day,model,log FROM frames JOIN decisions USING(id,day) "
            "WHERE day>0 ORDER BY id,day"
        ):
            audit = server.unpack(frame)["decisionAudit"]
            if audit.get("技术未执行窗口"):
                alerts.extend(check_frequency(db, arm, day, audit, server.unpack(log)))
    result = {"观察": counts, "不一致": errors, "社交告警": alerts}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
