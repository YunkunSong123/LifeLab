"""Optional changes to existing commitments. Never use class or model labels."""

from . import engine


def promised_hours(w):
    hours = {}
    for worker in w["people"]:
        deal = worker["contract"]
        if not worker["alive"] or not deal or deal[1] < w["day"]:
            continue
        owner = w["people"][deal[0]]
        if not owner["alive"] or owner["work"] is None or not owner["tool"]:
            continue
        shift = min(w["cfg"]["work_limit"], engine.HOURS[owner["work"] // 3])
        hours[owner["id"]] = shift
        hours[worker["id"]] = shift
    return hours


def coordinate(w, blocks, children=None):
    commitments = promised_hours(w)
    moved = 0
    for index, (original, guardians, hours) in enumerate(blocks):
        # Keep the original assignment in a tie. Reassign only complete blocks.
        original["care"] -= hours
        candidates = [
            g for g in guardians if not g.get("away") and g["care"] + hours <= 8
        ]
        if not candidates:
            original["care"] += hours
            continue

        def burden(g):
            if w["cfg"].get("rotate_care"):
                return (
                    sum(g.get("care_week", [])) + g["care"],
                    commitments.get(g["id"], 0),
                    g is not original,
                )
            return (
                commitments.get(g["id"], 0) + g["care"],
                sum(g.get("care_week", [])),
                g is not original,
            )

        chosen = min(candidates, key=burden)
        chosen["care"] += hours
        if children is not None:
            children[index]["care_provider"] = chosen["id"]
        if chosen is not original:
            moved += hours
            original["reasoning"].append(f"{chosen['name']}接手{hours}小时照护")
            chosen["reasoning"].append(f"经协调接手{hours}小时照护")
    return moved


def can_delay(p, shift):
    return bool(
        shift
        and 540 < p["busy"] <= 720
        and not p["queue"]
        and p["plan"]
        and p["plan"][-1][2] == "照护孩子"
        and p["care"] + shift <= 10
        and not p["sick"]
        and not p.get("away")
    )
