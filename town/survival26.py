"""Daily simulation thresholds, not physiological estimates."""

import json

from .policy import encode
from .work25 import InformedSession

FAST_DAYS = 14
MEAL_DEFICIT = 30
SLEEPLESS_DAYS = 3
SEVERE_MINUTES = 1440


def settle(p):
    meals = p["meals"]
    slept = p["minutes"].get("睡眠", 0)
    p["fastDays"] = p.get("fastDays", 0) + 1 if not meals else 0
    p["awakeDays"] = p.get("awakeDays", 0) + 1 if not slept else 0
    p["mealDeficit"] = max(0, p.get("mealDeficit", 0) + 2 - meals)
    p["severeDebt"] = max(0, p.get("severeDebt", 0) + 360 - slept)
    hunger = min(0.8, 0.05 * p["mealDeficit"] + 0.1 * p["fastDays"])
    fatigue = min(0.8, p["debt"] / 1800 + p["severeDebt"] / 2400)
    p["capacity26"] = round(max(0.1, (1 - hunger) * (1 - fatigue)), 6)
    causes = []
    if p["fastDays"] >= FAST_DAYS or p["mealDeficit"] >= MEAL_DEFICIT:
        causes.append("饥饿")
    if p["awakeDays"] >= SLEEPLESS_DAYS or p["severeDebt"] >= SEVERE_MINUTES:
        causes.append("睡眠不足")
    if causes:
        p["fatal26"] = "及".join(causes)


class SurvivalSession(InformedSession):
    def present(self, w, p, t, slot, choices, facts):
        view = super().present(w, p, t, slot, choices, facts)
        if slot in ("work", "market"):
            obs = json.loads(view.messages[1]["content"])
            obs["生存"] = (
                f"截至昨日连续零餐{p.get('fastDays', 0)}天，欠{p.get('mealDeficit', 0)}餐"
                f"（每天加2减实际餐数），连续未睡{p.get('awakeDays', 0)}天，"
                f"重度睡债{p.get('severeDebt', 0)}分钟（每天加360减实睡）。"
                f"分别达到{FAST_DAYS}天、{MEAL_DEFICIT}餐、{SLEEPLESS_DAYS}天、"
                f"{SEVERE_MINUTES}分钟任一即次晨死亡。缺餐或睡不足8小时降低工作、"
                f"学习及恢复效率，今日系数{p.get('capacity26', 1):.0%}。一份食材供3餐。"
            )
            view.messages[1]["content"] = encode(obs)
        return view
