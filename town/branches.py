"""Small, explicit policy changes for the registered paired study only."""

import random


def share_portions(w, people):
    """Redistribute existing portions before the first meal. No relending."""
    rng = random.Random(f"{w['seed']}/food/{w['day']}")
    queue = [p for p in people if not p["saved_food"] and not p.get("away")]
    rng.shuffle(queue)
    moved = 0
    for p in queue:
        family = set(p["parents"]) if p["age"] < 18 else set()
        if p["partner"] is not None:
            family.add(p["partner"])
        donors = [w["people"][i] for i in sorted(family)]
        donors = [
            q
            for q in donors
            if q["alive"]
            and q["age"] >= 18
            and not q.get("away")
            and q["saved_food"] >= 2
        ]
        if not donors:
            continue
        donor = rng.choice(donors)
        donor["saved_food"] -= 1
        p["saved_food"] += 1
        moved += 1
    return moved


def preserve(w, p):
    previous = p.get("excused")
    if previous == w["day"] - 1:
        return False
    if p["contract"] is None or p["contract"][1] < w["day"]:
        return False
    p["excused"] = w["day"]
    return True
