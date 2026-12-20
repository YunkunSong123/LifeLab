"""Treatment: facts available at the morning decision, never an action recommendation."""

import json

from . import batch21, economy, industry
from .policy import encode


def bulletin(world):
    """Read only public aggregate data before society.begin clears yesterday's services."""
    if world["day"] == 0:
        return None
    if world.get("minute") != 1440:
        raise ValueError("需要前一日完整结算")
    market = world["market"]
    previous = {
        "日": world["day"],
        "食材": {
            "供给份数": market["supply"],
            "有效需求含自用": market["demand"],
            "售出": market["sold"],
            "自用": market["ownUse"],
            "单价": market["price"],
        },
        "服务": {
            sector: [row["supply"], row["private"] + row["public"]]
            for sector, row in world["industry"].items()
            if sector in industry.PRICES
        },
    }
    if world["cfg"].get("balance42"):
        previous["招聘"] = {
            "昨日发布": sum(p.get("posted", 0) for p in world["people"]),
            "昨日未填": world["vacancies"],
            "说明": "今日岗位在报名后形成，昨日空缺不结转。",
        }
        previous["申请"] = {
            s: row["requests42"]
            for s, row in world["industry"].items()
            if s in industry.PRICES
        }
    return previous


def describe(action, price):
    if action == "pass":
        return "本窗口不报名，无本班工资或新增产出。原有库存仍可能售出。"
    if action == "seek":
        return "匹配并接受岗位后拿工资，产出归雇主；未受雇可能转自营。"
    if action == "crew":
        return "尝试经营并招聘。成交前先付工资，可能未能购置设备或招到人。"
    sector = industry.SECTORS[int(action.removeprefix("job"))]
    food = sector == "农业"
    quantity = 4 if food else 1
    unit_cost = 4 if food else economy.UNIT_COST
    unit_price = price if food else industry.PRICES[sector]
    return {
        "产出": "食材" if food else sector + "服务",
        "每批份数": quantity,
        "一批投入": quantity * unit_cost,
        "一批按标价全售毛利": quantity * (unit_price - unit_cost),
        "一批未售当期收支": -quantity * unit_cost,
    }


def inform(view, world, person, previous):
    if (previous["日"] if previous else 0) != world["day"] - 1:
        raise ValueError("市场记录日期不符")
    obs = json.loads(view.messages[1]["content"])
    shown = {}
    for option in obs["选项"]:
        action = view.mapping[option["编号"]]
        option["结算说明"] = describe(action, world["price"])
        if action.startswith("job") and previous:
            sector = industry.SECTORS[int(action[3:])]
            if sector in industry.PRICES:
                shown[sector] = previous["服务"][sector]
    if previous:
        obs["昨日市场"] = {
            "日": previous["日"],
            "食材": previous["食材"],
            "相关服务（供应、成交含公共采购）": shown,
        }
        if "招聘" in previous:
            obs["昨日市场"]["招聘"] = previous["招聘"]
            obs["昨日市场"]["居民加购申请含免费课"] = {
                s: previous["申请"][s] for s in shown
            }
        history = person["personal"]
        if history and history[-1][0] == previous["日"]:
            obs["昨日实际用餐次数"] = history[-1][-1]
    else:
        obs["昨日市场"] = "开镇首日，暂无历史"
    rest = obs.get("上日生活记录", {})
    if "缺餐数" in rest:
        rest["用餐时无余粮的尝试次数"] = rest.pop("缺餐数")
    obs["生产与生活"] = (
        "职业选项是自营，按实际产出付成本，卖出才有销售收入，不领固定工资。"
        "表中按一批举例，不保证产量、成交或净收益。实际可能零产出或多批，资金或原料不足可减产。"
        "农业产出进入待售库存，晚市取得一份食材可供"
        f"{economy.SERVINGS_PER_UNIT}餐。餐饮提供加工服务，不生产食材。"
        "购入和自用均需参与晚市，可能缺货。其他行业服务可由居民或公共部门按规则购买。"
    )
    view.messages[1]["content"] = encode(obs)
    return view


class InformedSession(batch21.Session):
    """One session per day, with a detached copy of the last market bulletin."""

    def __init__(self, world, plan, pool, send):
        self.previous = bulletin(world)
        super().__init__(world["initial"], world["seed"], plan, pool, send)

    def present(self, w, p, t, slot, choices, facts):
        view = super().present(w, p, t, slot, choices, facts)
        return inform(view, w, p, self.previous) if slot == "work" else view
