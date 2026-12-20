"""Resume formal34 without crossing the first world's terminal checkpoint."""

import json
import os
import sys
from contextlib import contextmanager
from datetime import datetime
from unittest.mock import patch

from town import launch21, launch29, launch40, meter21, policy

FOLDER = launch40.FOLDER
SNAPSHOT = FOLDER / "checkpoints/day185"
PAUSE = FOLDER / "PAUSE"
EXCLUSIVE = launch21.exclusive


class WorldOneComplete(Exception):
    """Stop the sequential runner before it can enter world two."""


class WorldOneJournal(meter21.Journal):
    def latest(self, i):
        world = super().latest(i)
        if i == 1 and world and world["seed"] == 210801:
            return world
        if i != 2 or not world or world["seed"] != 210802 or world["day"] != 0:
            raise ValueError("仅可续跑世界一，须保留两个已登记的初始世界")

        # Both initialization and the transition to the next world read arm 2.
        # At the latter point the final day's surveys, state and log are committed.
        check_baseline(self.db)
        first = self.latest(1)
        if first["day"] < 1080 and any(p["alive"] for p in first["people"]):
            return world
        raise WorldOneComplete(first["day"])


def check_baseline(db):
    count, baseline = db.execute(
        "SELECT count(*),count(CASE WHEN k LIKE '210802/0/%' THEN 1 END) "
        "FROM calls WHERE k LIKE '210802/%'"
    ).fetchone()
    if (count, baseline) != (100, 100):
        raise ValueError("世界二应只有原来的 100 份入镇问卷")


@contextmanager
def scoped_lock(folder):
    with EXCLUSIVE(folder):
        if folder != FOLDER:
            yield
            return
        proof = launch29.read(SNAPSHOT / "verification.json")
        spec = launch29.read(FOLDER / "manifest.json")
        if (
            policy.fingerprint(spec) != proof["manifest"]
            or launch21.STAGES["formal"] != ([210801, 210802], 1080)
            or (FOLDER / "world1-complete.json").exists()
        ):
            raise ValueError("正式档案或续跑范围不符")
        if PAUSE.exists():
            if (
                launch40.database_hash(FOLDER) != proof["database"]
                or launch40.database_hash(SNAPSHOT) != proof["database"]
            ):
                raise ValueError("仅允许解除已核验的第 185 天暂停")
            PAUSE.rename(FOLDER / "resumed-day185.flag")
        try:
            (FOLDER / "experiment.pid").write_text(str(os.getpid()), encoding="ascii")
            yield
        except WorldOneComplete as end:
            PAUSE.touch()
            day = end.args[0]
            calls, cost = launch40.ledger(FOLDER, spec, {1: day, 2: 0})
            result = dict(
                finished=datetime.now().astimezone().isoformat(timespec="seconds"),
                world=1,
                day=day,
                world2Day=0,
                formalCalls=calls,
                formalCost=cost,
                remaining=round(launch40.budget(spec) - cost, 10),
            )
            with (FOLDER / "world1-complete.json").open("x", encoding="utf8") as out:
                json.dump(result, out, ensure_ascii=False, indent=2)
            print("世界一已结束，世界二未推进", result, flush=True)
        except BaseException:
            PAUSE.touch()
            raise


def main():
    if sys.argv[1:] != ["--start-formal"]:
        raise SystemExit("仅支持 --start-formal 续跑世界一")
    with (
        patch.object(launch21, "exclusive", scoped_lock),
        patch.object(meter21, "Journal", WorldOneJournal),
    ):
        launch40.main()


if __name__ == "__main__":
    main()
