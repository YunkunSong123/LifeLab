"""Synthetic birthday and school closure fixtures, separate from population runs."""

from unittest.mock import patch

from . import engine, structure
from .diagnose import save
from .resilience_start import OUT


def family(birthday, **options):
    cfg = dict(year=360, event_rate=0, child_growth=True, care=0)
    cfg.update(options)
    w = engine.legacy(8, 172, cfg)
    child = engine.resident(8, 2 - birthday * 360, [0, 1])
    child["age"] = birthday - 1
    w["people"].append(child)
    for parent in w["people"][:2]:
        parent["kids"].append(8)
    return w, child


def run(birthday, **options):
    w, child = family(birthday, **options)
    original = structure.before_accounts

    def conditions(world, people, jobs, note):
        original(world, people, jobs, note)
        world["school_closed"] = world["day"] == 3
        if world["day"] == 4 and child["age"] < 18:
            child["sick"] = True

    with patch.object(structure, "before_accounts", conditions):
        for day in range(1, 15):
            engine.advance(w)
            yield dict(
                birthday=birthday,
                day=day,
                age=child["age"],
                job=child["job"],
                schoolClosed=w["school_closed"],
                sick=child["sick"],
                meals=child["meals"],
                careKind=child.get("care_kind", ""),
                careMinutes=child.get("care_minutes", ""),
                schoolMinutes=child.get("school_minutes", ""),
                educationTotal=child.get("education_total", ""),
                readiness=child.get("readiness") if child["age"] < 18 else "",
                general=child["general"],
            )


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True, parents=True)
    save("development.csv", [row for age in (6, 18) for row in run(age)], OUT)
