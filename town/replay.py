"""Rebuild the two study worlds for the console without overwriting any saves."""

import csv
from contextlib import closing
from pathlib import Path

from .engine import legacy as create
from .server import DATABASE, Archive


def main():
    root = Path(__file__).resolve().parent.parent
    folder = root / "runs"
    folder.mkdir(exist_ok=True)
    path = folder / DATABASE
    if path.exists():
        raise SystemExit("已存在研究存档。请在新的解压目录复建，不覆盖已有进度。")
    with closing((archive := Archive(path, historical=True)).db):
        archive.add(create(100, 43))
        for world in (1, 2):
            for day in range(0, 1080, 30):
                archive.step(world, day, 30)
                if (day + 30) % 360 == 0:
                    print("world", world, "day", day + 30, flush=True)
        source = folder / "economy07-100-2-1080-market.csv"
        if not source.exists():
            source = root / "results" / source.name
        if source.exists():
            with source.open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            for world in (1, 2):
                expected = [row for row in rows if int(row["seed"]) == 41 + world]
                for actual, row in zip(archive.history(world), expected, strict=True):
                    if any(str(value) != row[key] for key, value in actual.items()):
                        raise ValueError((world, actual["day"]))
            print("All daily metrics agree with the batch export.")


if __name__ == "__main__":
    main()
