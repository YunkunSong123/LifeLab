"""Economic choices use own experience and prices. No class or aggregate rank inputs."""

from math import exp

UNIT_COST = 1
SERVINGS_PER_UNIT = 3
PANTRY_CAPACITY = 3 * SERVINGS_PER_UNIT


def restock(portions, target_units):
    """Only order whole packs that fit, net of the existing household stock."""
    capacity = (PANTRY_CAPACITY - portions) // SERVINGS_PER_UNIT
    return max(0, min(capacity, target_units - portions // SERVINGS_PER_UNIT))


SKILL_LIMIT = 30
BASE_OUTPUT = 14 / 9  # expectation of the unassisted 0,1,2,3 production draw


def retain_skills(p):
    # One day of depreciation, offset by actual practice and study.
    p["specialty"] = [v * 0.5 ** (1 / 360) for v in p["specialty"]]
    p["general"] *= 0.5 ** (1 / 720)
    p["skill"] = max(p["specialty"]) + p["general"]


def learn(p, gain, family=None):
    # No identical linear gain all the way to a hard ceiling.
    if family is None:
        room = 10 - p["general"]
        p["general"] += room * (1 - exp(-gain / 10))
    else:
        room = 20 - p["specialty"][family]
        p["specialty"][family] += room * (1 - exp(-gain / 20))
    p["skill"] = p["general"] + max(p["specialty"])


def proficiency(p, family):
    return p["general"] + p["specialty"][family]


def yield_estimate(p, family):
    return (
        BASE_OUTPUT
        + int(p["tool"] > 0)
        + int(p.get("upgraded", False))
        + int(p.get("lines", 0) > 0)
        + min(0.35, proficiency(p, family) * 0.012)
    )


def revenue_margin(w, p):
    if not w["cfg"].get("civic") or p.get("work") is None:
        return w["price"] * p.get("sell_rate", w.get("sell_rate", 1)) - UNIT_COST
    from .industry import PRICES, SECTORS

    sector = SECTORS[p["work"]]
    if sector == "农业":
        public = w.get("sell_rate", 1)
        local = p.get("sell_rate", public if w["cfg"].get("balance42") else 1)
        return 4 * (w["price"] * (0.5 * public + 0.5 * local) - 4)
    return PRICES[sector] * w.get("fillRates", {}).get(sector, 0.6) - UNIT_COST


def expected_margin(w, p, family, hours, normal):
    # Only use information from completed days. Never use today's realized orders.
    units = yield_estimate(p, family) * hours / normal
    return revenue_margin(w, p) * units


def quote(w, p, normal):
    # Cap the pay at the estimated additional contribution of a new worker.
    hours = min(w["cfg"]["work_limit"], normal)
    # A new recruit's specialization is not yet known.
    units = (
        (BASE_OUTPUT + 1 + int(p.get("upgraded", False)) + int(p.get("lines", 0) > 0))
        * hours
        / normal
    )
    margin = revenue_margin(w, p) * units
    ceiling = max(0, int(margin))
    if not ceiling:
        return 0
    # Blend the last posted price and the current break-even estimate.
    base = 0.8 * margin
    prior = p.get("last_quote", base)
    pressure = int(p.get("unfilled", 0) > 0) + round(5 * w.get("shortage", 0))
    pressure += int(p.get("profit", 0) > 0) - int(p.get("profit", 0) < 0)
    pressure -= int(p.get("dominant", False))
    return max(1, min(ceiling, round((prior + base) / 2 + pressure)))


def outside_option(w, p, normal):
    """Compare an available wage with the same resident's feasible solo activity."""
    if p["cash"] < UNIT_COST:
        return 0
    hours = min(w["cfg"]["work_limit"], normal, 10 - p["care"])
    estimate = expected_margin(w, p, p["work"] // 3, hours, normal)
    if p.get("solo_net") is not None:
        estimate = (estimate + p["solo_net"]) / 2
    return max(0, estimate - 0.4 * hours)


def record_production(w, p, owner, units, transfer):
    civic = w["cfg"].get("civic") and owner.get("work") is not None
    unit_cost = UNIT_COST
    if civic:
        from .industry import SECTORS

        if SECTORS[owner["work"]] == "农业":
            unit_cost = 4
    made = min(units, owner["cash"] // unit_cost)
    cost = made * unit_cost
    transfer(w, owner, None, cost, "生产投入")
    owner["input_cost"] += cost
    if civic:
        from .industry import production

        production(w, owner, made)
    else:
        owner["stock"] += made
    if made < units:
        p["reasoning"].append(f"投入资金不足，少生产 {units - made} 件")
    return made


def rolling_counts(p, position):
    trail = p["labor_days"]
    recent = trail[-84:]
    return (
        len(recent) == 84
        and all(recent[i : i + 28].count(position) >= 15 for i in (0, 28, 56)),
        len(recent) == 84 and recent.count(position) >= 43,
        len(trail) == 180 and trail.count(position) >= 91,
    )


def labor_metrics(adults):
    result = {
        "eligible84": sum(len(p["labor_days"]) >= 84 for p in adults),
        "eligible180": sum(len(p["labor_days"]) >= 180 for p in adults),
    }
    for label, role in (("Boss", "雇主"), ("Worker", "受雇")):
        counts = [rolling_counts(p, role) for p in adults]
        for index, key in enumerate(("aligned", "majority84", "majority180")):
            result[key + label] = sum(row[index] for row in counts)
    return result
