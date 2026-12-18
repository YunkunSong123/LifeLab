"""Append paired schedule and household branches to a dedicated console archive."""

from contextlib import closing
from itertools import product

from .food_trial import CONDITIONS as FOOD
from .schedule_trial import CONDITIONS, ROOT
from .server import DATABASE, Archive


def main():
    path = ROOT / "runs" / DATABASE
    if not path.exists():
        raise SystemExit("请先在空目录用 python -m town.replay 重建原世界。")
    with closing((archive := Archive(path)).db):
        settings = {arm: CONDITIONS[arm] for arm in ("combined", "flex")}
        settings["supper"] = FOOD["supper"]
        settings["recovery"] = FOOD["recovery"]
        for arm, parent in product(settings, (1, 2)):
            if archive.last(parent) is None or archive.last(parent) < 1080:
                raise SystemExit("请先复建两个完整的三年世界。")
            source = archive.get(parent, 720)
            if source["seed"] != parent + 41 or source["initial"] != 100:
                raise SystemExit("原始世界与协议不符。")
            source["cfg"].update(settings[arm])
            existing = archive.db.execute(
                "SELECT id FROM worlds WHERE parent=? AND origin=720", (parent,)
            ).fetchall()
            if any(archive.get(i, 720)["cfg"] == source["cfg"] for (i,) in existing):
                print("Matching branch already exists for", parent)
                continue
            world = archive.add(source, parent)
            for day in range(720, 1080, 30):
                archive.step(world, day, 30)
            print(
                "branch",
                world,
                "seed",
                source["seed"],
                "day",
                archive.last(world),
                flush=True,
            )


if __name__ == "__main__":
    main()
