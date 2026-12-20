"""In-memory unit test inputs. Never register these as paid runs."""

from copy import deepcopy

from town import batch21, launch21, launch28, launch29, launch30
from town.v49c.limits import SCHEDULE


def social_spec(plan):
    spec = launch28.specification(plan)
    spec.update(
        stage="offline",
        settings=launch30.SETTINGS,
        combinedLimit=launch30.TOTAL,
        previousSpend={"synthetic": 1.0},
    )
    return spec, spec["combinedLimit"] - sum(spec["previousSpend"].values())


def dispatch_spec():
    spec = launch29.read(launch21.ROOT / "plan/settings.json")
    spec["stage"] = "offline"
    spec["combinedLimit"] = spec["budgetCNY"]["limit"]
    spec["assignments"] = {
        str(seed): batch21.AgentSession(100, seed, plan=spec).routes
        for seed in spec["worldSeeds"]
    }
    # All synthetic calls use the current settings, including the initial survey.
    closed = dict.fromkeys(spec["assignments"], -1)
    first = dict.fromkeys(spec["assignments"], 0)
    spec["continuation49e"] = {"closedDays": closed, "legacyWindows": []}
    spec["continuation49f"] = {"firstDay": first}
    spec["continuation49g"] = {"firstDay": first}
    spec["continuation49j"] = {"closedDays": closed}
    spec["transport49c"] = deepcopy(SCHEDULE)
    spec["parallel49h"] = {}
    return spec
