"""Scoped adapters for the frozen 0.48c engine. Use only in a dedicated candidate process."""

from contextlib import contextmanager
from unittest.mock import patch

from .. import clockwork, economy, engine, feedback30, institutions, society
from . import jobs


def preview(w, p, job, hours):
    profile = jobs.JOBS[job]
    family = job // 3
    estimate = economy.expected_margin(w, {**p, "work": job}, family, hours, engine.HOURS[family])
    energy, pressure = jobs.conditions(p, job, hours)
    match = "合兴趣" if p["interest49"] == profile.interest else "普通"
    return (
        f"毛利约{estimate:.2f}币，基础耗能{energy:g}，精神负荷{pressure:g}，"
        f"劳动产出额外波动±{profile.spread}%，{match}"
    )


def explain_jobs(view, w, p, obs):
    for option in obs["选项"]:
        pick = view.mapping[option["编号"]]
        if pick.startswith("job"):
            job = int(pick[3:])
            option["常规班估算"] = preview(w, p, job, option["预计常规自营小时"])
    obs["工作体验"] = (
        f"个人兴趣为{p['interest49']}。毛利按历史成交率估算，未扣税费，缺料、资金不足或滞销会减收。"
        "熟练可增产减压，有产出时兴趣和熟练可改善心情。连续做同一职业或近7天超过42小时会增压。"
    )


@contextmanager
def careers():
    original_begin = society.begin
    original_inputs = institutions.inputs
    original_produce = clockwork.produce
    original_physiology = clockwork.physiology
    original_update = engine.update_person
    original_estimate = economy.expected_margin
    original_margin = economy.revenue_margin
    original_quote = economy.quote
    original_explain = feedback30.explain
    original_supplement = feedback30.supplement

    def begin(w, real):
        original_begin(w, real)
        jobs.prepare(w)

    def inputs(w, p, owner, units):
        # Capacity and disasters already applied. Rationing and cash limits still bind.
        units = jobs.output(w, p, owner, units)
        p["beforeInputs"] = units
        return original_inputs(w, p, owner, units)

    def produce(w, p, r):
        owner = w["people"][p["worker"]] if p["worker"] is not None else p
        job = owner["work"]
        hours = p["minutes"]["工作"] / 60
        skill = jobs.mastery(p, job)
        energy, pressure = jobs.conditions(p, job, hours)
        original_produce(w, p, r)
        jobs.complete(p, job, hours, energy, pressure, skill)

    def physiology(p, t, *, balance42=False):
        # The original clock flushes an entire quarter at once, including split activities.
        # Apply the difference before its zero clamp so a lighter job cannot refill energy.
        if t % 15 == 0 and t != p["accounted"]:
            minutes = p["pending"].get("工作", 0)
            if p["plan"][-1][4] == "工作":
                minutes += t - p["accounted"]
            if minutes:
                job = p["work"] if p["job"] == "夜间自营" else jobs.INDEX[p["job"]]
                p["energy"] -= (jobs.JOBS[job].energy - 5) * minutes / 60
        original_physiology(p, t, balance42=balance42)

    def update(w, p, r):
        jobs.settle(p)
        original_update(w, p, r)

    def estimate(w, p, family, hours, normal):
        value = original_estimate(w, p, family, hours, normal)
        if p.get("work") is None:
            return value
        change = jobs.productivity(p, p["work"]) - 1
        return value * (1 + jobs.labor_share(p, p) * change)

    def quote(w, p, normal):
        # Scale the forecast inside the existing bid rule, including its break-even cap.
        # The applicant is still unknown. Never rewrite an agreed wage or a unit price.
        return original_quote(w, {**p, "newHire49": True}, normal)

    def margin(w, p):
        per_batch = original_margin(w, p)
        if p.get("newHire49") and p.get("work") is not None:
            change = jobs.JOBS[p["work"]].start / 100 - 1
            return per_batch * (1 + jobs.labor_share(p) * change)
        return per_batch

    def explain(view, w, p, slot, obs):
        original_explain(view, w, p, slot, obs)
        if slot == "work":
            explain_jobs(view, w, p, obs)

    def supplement(w, p, choice, detail):
        original_supplement(w, p, choice, detail)
        if choice["slot"] == "work" and p.get("shift49"):
            detail["工作体验"] = p["shift49"].copy()

    with (
        patch.object(society, "begin", begin),
        patch.object(institutions, "inputs", inputs),
        patch.object(clockwork, "produce", produce),
        patch.object(clockwork, "physiology", physiology),
        patch.object(engine, "update_person", update),
        patch.object(economy, "expected_margin", estimate),
        patch.object(economy, "quote", quote),
        patch.object(economy, "revenue_margin", margin),
        patch.object(feedback30, "explain", explain),
        patch.object(feedback30, "supplement", supplement),
    ):
        yield
