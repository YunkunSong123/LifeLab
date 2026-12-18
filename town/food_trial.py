"""Paired food access audit. Market resources are captured before any order."""

from collections import Counter

from .diagnose import ROOT, Observation, run_study, save, trial

OUT = ROOT / "runs" / "audit10"
CONDITIONS = {
    "baseline": {},
    "flex": {"flex_start": True},
    "recovery": {"flex_start": True, "recover_food": True},
    "joint": {"flex_start": True, "joint_food": True},
    "supper": {"flex_start": True, "family_supper": True},
    "bothFood": {"flex_start": True, "joint_food": True, "family_supper": True},
}


SENSITIVITY = {"half": {**CONDITIONS["recovery"], "recovery_percent": 50}}


class FoodObservation(Observation):
    def before_market(self, people, price):
        super().before_market(people, price)
        self.price = price
        self.before = {}
        for p in people:
            spending = Counter()
            for reason, change in p["balance"]:
                if change < 0:
                    spending[reason] -= change
            self.before[p["id"]] = dict(
                opening=p["start"],
                cash=p["cash"],
                pantry=p["pantry"],
                stock=p["stock"],
                aid=spending["抚养"],
                daycare=spending["托育"],
                inputs=spending["生产投入"],
                wages=p["paid"],
                care=p["care"],
                ordered=int(p["ordering"]),
                partner=p["partner"],
                away=bool(p.get("away")),
                age=p["age"],
            )


def dispatch(task):
    trace = []
    streaks = Counter()
    seed, arm = task

    def measure(w, obs, c):
        price = obs.price
        market = w["market"]
        c["priceSum"] = price
        c["recovered"] = market.get("recovered", 0)
        c["recoveryCost"] = market.get("recoveryCost", 0)
        c["familyMeals"] = market.get("familyMeals", 0)
        c["otherSupport"] = market.get("otherSupport", 0)
        c["adultReceived"] = c["childReceived"] = 0
        c["wastedPacks"] = market["waste"]
        c["salesPacks"] = market["sold"]
        for i, row in obs.before.items():
            p = w["people"][i]
            meals = p["meals"]
            adult = row["age"] >= 18
            kind = "adult" if adult else "child"
            c[kind + "Meals"] += meals
            c[kind + "Received"] += p.get("meal_received", 0)
            c[kind + "Gap"] += max(0, 3 - meals)
            c[kind + "UnderThree"] += int(meals < 3)
            c[kind + "One"] += int(meals == 1)
            if not adult:
                c["childMisses"] += p["missed_meals"]
            c["carePaid"] += row["daycare"]
            c["supportPaid"] += row["aid"]
            if meals:
                streaks[i] = 0
                continue
            streaks[i] += 1
            c[kind + "Repeat"] += int(streaks[i] >= 2)
            c[kind + "Week"] += int(streaks[i] >= 7)
            if not row["ordered"]:
                cause = "absent"
            elif (
                row["cash"] < price
                and not row["stock"]
                and not row["pantry"]
                and not p["food"]
            ):
                cause = "short"
            elif row["cash"] >= price and not p["food"]:
                cause = "unfilled"
            else:
                cause = "other"
            relatives = [row["partner"]] if adult else p["parents"]
            kin = [
                obs.before[j]
                for j in relatives
                if j in obs.before
                and obs.before[j]["age"] >= 18
                and not obs.before[j]["away"]
            ]
            spare = sum(max(0, k["cash"] - price) for k in kin)
            if cause == "short":
                c[kind + "Short"] += 1
                c[kind + "SingleAffordable"] += int(row["cash"] * 3 >= price)
                c[kind + "NoCash"] += int(not row["cash"])
                c[kind + "KinCover"] += int(row["cash"] + spare >= price)
                c[kind + "KinFood"] += int(any(k["pantry"] >= 2 for k in kin))
                c[kind + "PaidChild"] += int(row["aid"] > 0)
                c[kind + "AfterAid"] += int(row["cash"] + row["aid"] >= price)
            trace.append(
                dict(
                    seed=seed,
                    arm=arm,
                    day=w["day"],
                    person=i,
                    group=kind,
                    reason=cause,
                    price=price,
                    streak=streaks[i],
                    kin=len(kin),
                    spareCash=spare,
                    kinPantry=sum(k["pantry"] for k in kin),
                    kinStock=sum(k["stock"] for k in kin),
                    remaining=market["supply"] - market["sold"] - market["ownUse"],
                    **row,
                )
            )
        if c["adultReceived"] + c["childReceived"] != c["familyMeals"]:
            raise ValueError("家庭分餐记账不一致")
        if c["adultShort"] != c["noMoneyOrStock"]:
            raise ValueError("cash classification differs")

    rows = trial(
        task,
        settings=(CONDITIONS | SENSITIVITY)[arm],
        metrics=measure,
        observer=FoodObservation,
    )
    save(f"zero-{seed}-{arm}.csv", trace, OUT)
    return rows


if __name__ == "__main__":
    from argparse import ArgumentParser

    parser = ArgumentParser()
    parser.add_argument(
        "--sensitivity",
        action="store_true",
        help="Run only the half-usable stress test",
    )
    if not parser.parse_args().sensitivity:
        run_study(CONDITIONS, dispatch, OUT)
    run_study(SENSITIVITY, dispatch, OUT, prefix="sensitivity")
