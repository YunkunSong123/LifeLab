"""Build a control and multiple policy branches without replacing any saved worlds."""

from contextlib import closing
from pathlib import Path

from .engine import legacy as create
from .experiment import SCENARIOS
from .server import DATABASE, Archive
from .shocks import REGIMES


def main():
    folder = Path(__file__).resolve().parent.parent / "runs"
    folder.mkdir(exist_ok=True)
    db = Archive(folder / DATABASE)
    with closing(db.db):
        parent = db.add(create(100, 42, SCENARIOS["quiet"]))
        for day in [0, 30]:
            db.step(parent, day, 30)
        print("quiet", parent)
        for scenario in ("automation", "expanded", "wave", "insured", *REGIMES):
            branch = db.view(
                dict(action="fork", id=parent, day=30, cfg=SCENARIOS[scenario])
            )
            db.step(branch["id"], 30, 30)
            print(scenario, branch["id"])


if __name__ == "__main__":
    main()
