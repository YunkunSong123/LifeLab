"""Install a paired replay in the local viewer, without modifying existing worlds."""

import json
from contextlib import closing

from .report import ROOT
from .resilience_start import START, TOWNS
from .resilience_trial import ARMS
from .server import DATABASE, Archive


def main():
    seed = TOWNS[0]
    start = START / f"start-{seed}.json"
    folder = ROOT / "runs"
    folder.mkdir(exist_ok=True)
    archive = Archive(folder / DATABASE)
    with closing(archive.db):
        parent = None
        for arm in ("control", "combined"):
            w = json.loads(start.read_text("utf8"))
            w["cfg"].update(ARMS[arm])
            w["demo12"] = arm
            ids = archive.db.execute(
                "SELECT id FROM worlds WHERE origin=720 AND seed=? AND parent IS ?",
                (seed, parent),
            )
            i = next((j for (j,) in ids if archive.get(j, 720) == w), None)
            if i is None:
                i = archive.add(w, parent)
            print(i, arm, flush=True)
            while (day := archive.last(i)) < 1080:
                archive.step(i, day, min(30, 1080 - day))
            parent = i


if __name__ == "__main__":
    main()
