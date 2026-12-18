"""Primary 2 x 2 design plus two exploratory rotation paths per seed."""

from .diagnose import ROOT, run_study, trial

OUT = ROOT / "runs" / "audit09"
CONDITIONS = {
    "baseline": {},
    "flex": {"flex_start": True},
    "coordinate": {"coordinate_care": True},
    "rotation": {"rotate_care": True},
    "rotationFlex": {"rotate_care": True, "flex_start": True},
    "combined": {"flex_start": True, "coordinate_care": True},
}


def observe(w, observation, c):
    c["sevenCare"] = c["eligibleCare"] = 0
    c["exposed"] = sum(end >= w["day"] for _, end, _ in observation.prior.values())
    c["movedHours"] = w["care_moved"]
    c["careMinutes"] = c["lateWorkers"] = c["missedMarketWindow"] = 0
    c["lateShifts"] = c["lateMissedMarket"] = c["paidMinutes"] = 0
    for p in w["people"][: w["initial"]]:
        care = p["minutes"].get("照护", 0)
        if p["care"] * 60 != care:
            raise ValueError(("care duration", w["day"], p["id"], p["care"], care))
        # Observer-only rolling count, disconnected from decisions.
        streak = p.get("observed_streak", 0) + 1 if care else 0
        p["observed_streak"] = streak
        if w["day"] >= 727 and care:
            c["eligibleCare"] += 1
            c["sevenCare"] += int(streak >= 7)
        c["careMinutes"] += care
        c["paidMinutes"] += (
            p["minutes"].get("工作", 0) if p["worker"] is not None else 0
        )
        missed = any(k == "晚市" for _, k, _ in p["missed"])
        c["missedMarketWindow"] += missed
        if p["late_shift"] and p["hours"]:
            c["lateShifts"] += 1
            c["lateWorkers"] += p["worker"] is not None
            c["lateMissedMarket"] += missed
            if p["care"] + p["hours"] > 10:
                raise ValueError("照护与工作总时长超限")
            if not (p["staff"] or p["worker"] is not None):
                raise ValueError("错峰仅限既有承诺")
            if any(a[1] != b[0] for a, b in zip(p["plan"], p["plan"][1:])):
                raise ValueError("日历存在重叠或缺口")


def dispatch(task):
    return trial(task, settings=CONDITIONS[task[1]], metrics=observe)


if __name__ == "__main__":
    run_study(CONDITIONS, dispatch, OUT)
