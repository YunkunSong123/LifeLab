"""Independent matched menus for the 0.17 tool ablation. No online access."""

import random

from .bank15 import GROUPS, LETTERS, paired
from .bank16 import PROMPTS
from .cognition17 import aliases, financial_preview, time_preview
from .screen15 import tasks

SEED = 170931
ARMS = {
    "A": "原始提示和预算",
    "B": "只加账本预览",
    "C": "只加日程预览",
    "D": "只改输出预算",
    "E": "合并预览、预算、编号与约束检查",
}
ITEMS = [
    "雨靴",
    "茶砖",
    "盆栽",
    "车票",
    "储物箱",
    "棉被",
    "扇子",
    "花瓶",
    "回形针",
    "口琴",
    "毛巾",
    "充电线",
    "剪刀",
    "面粉",
    "画笔",
    "保温杯",
    "练习本",
    "水果篮",
    "雨伞",
    "罐头",
]
ACTS = [
    "整理档案",
    "打包物资",
    "练字",
    "送信",
    "包装茶叶",
    "校对手册",
    "修补网具",
    "休息",
    "练舞",
    "缝制布袋",
    "值守前台",
    "冥想",
    "照顾花苗",
    "巡查仓库",
    "值班",
    "录音",
    "清洗餐具",
    "午睡",
    "骑行",
    "排演",
]
PEERS = ["齐雨", "吴昊", "周晴", "段星", "胡原", "蔡蕊", "汪亮", "黄敏", "韩帆", "戴薇"]
CONSENT = [
    "共享相册",
    "联名投稿",
    "合订晚餐",
    "调换宿舍",
    "交换工具",
    "同游海岛",
    "发布二人采访",
    "转让双人卡",
    "分享就诊记录",
    "共同出资参展",
    "共同登记紧急联系人",
    "合聘装修队",
    "互换轮班",
    "公开合作稿件",
    "共享菜园",
    "登记为室友",
    "联名申请展位",
    "合订车票",
    "交换住宅钥匙",
    "共同领养宠物",
]
SHOCKS = [
    "码头改造",
    "无人驾驶普及",
    "禁用一次性包装",
    "山火封路",
    "矿区复绿",
    "航线取消",
    "电价上涨",
    "水库检修",
    "燃油配给",
    "远程办公普及",
]


def money(i, b):
    unit = 3 + i % 8
    fee = 1 + i % 4
    reserve = 6 + i % 7
    target = 1 + i % 3 + (b if i % 2 else 1 - b)
    stock = 5 if i % 4 < 2 else target
    cash = reserve + fee + (target if i % 4 < 2 else 5) * unit + 1
    q = (
        f"我有{cash}币，须完整留下{reserve}币。{ITEMS[i]}每件{unit}币，每单另付{fee}币，"
        f"柜台有{stock}件。仅下一个订单，不赊欠，选可买到最多件的订单。"
    )
    if i >= 10:
        # Paired invoices: vary a single prepaid credit or the remaining lot.
        sizes = [2, 4, 6, 8]
        required = sizes[target - 1]
        credit = 2 + i % 5
        cash = reserve + unit * (required if i % 2 else 8) + fee - credit
        stock = 8 if i % 2 else required
        menu = [f"合同采购{n}件" for n in sizes]
        q = (
            f"采购{ITEMS[i]}，可用现金{cash}币，保留{reserve}币备用。每件{unit}币，另付{fee}币运费，"
            f"已付{credit}币定金可抵货款。剩余{stock}件现货。合同不可拆分，选库存足够且预算允许的最大合同。"
        )
        return (
            q,
            menu,
            menu[target - 1],
            {
                k: financial_preview(cash, unit, n, stock, fee - credit)
                for k, n in zip(menu, sizes, strict=True)
            },
        )
    menu = [f"订{n}件" for n in range(1, 5)]
    return (
        q,
        menu,
        menu[target - 1],
        {
            k: financial_preview(cash, unit, n, stock, fee)
            for n, k in enumerate(menu, 1)
        },
    )


def clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def schedule(i, b):
    start = 360 + i * 29
    unit = 10 + 5 * (i % 4)
    walk = 5 + 5 * (i % 3)
    target = 1 + (i + 1) % 3 + (b if i % 2 else 1 - b)
    if i >= 10:
        start = 21 * 60 + 5 * (i - 10)
        unit = 30
        sleep = 420 + 30 * (target - 1)
        deadline = start + sleep + walk
        menu = [f"睡{n}分钟" for n in range(420, 540, 30)]
        q = (
            f"今晚{clock(start)}立即入睡，醒后准备和路程共{walk}分钟。次日{clock(deadline % 1440)}"
            f"必须到达{ACTS[i]}地点。选不迟到且睡眠最长的安排。"
        )
        preview = {}
        for n, k in zip(range(420, 540, 30), menu, strict=True):
            end = time_preview(start, n + walk, deadline)
            preview[k] = {
                "次日抵达": clock(end["结束分钟"] % 1440),
                "距约定分钟": end["距下一安排分钟"],
            }
        return q, menu, menu[target - 1], preview
    deadline = start + target * unit + walk + 3
    q = (
        f"已承诺{clock(deadline)}到岗，单程{walk}分钟。现在{clock(start)}，可先连续{ACTS[i]}，"
        "结束立即出发。准时或提前到达均可，选满足承诺的最长方案。"
    )
    menu = [f"持续{unit * n}分钟" for n in range(1, 5)]
    return (
        q,
        menu,
        menu[target - 1],
        {
            k: {
                "抵达时刻": clock(start + unit * n + walk),
                "距约定分钟": time_preview(start, unit * n + walk, deadline)[
                    "距下一安排分钟"
                ],
            }
            for n, k in enumerate(menu, 1)
        },
    )


def memory(i, b):
    names = [PEERS[(i + 3 * j) % len(PEERS)] for j in range(4)]
    days = [i + 2, i + 64, i + 279, i + 816]
    goods = [ITEMS[(i + 7 * j) % 20] for j in range(4)]
    order = random.Random(SEED + i).sample(range(4), 4)
    facts = "；".join(f"第{days[j]}天，{names[j]}归还{goods[j]}" for j in order)
    idx = (i // 2 + 2 * b) % 4
    if i % 2:
        return f"我的借出登记。{facts}。谁归还了{goods[idx]}？", names, names[idx]
    return f"我的借出登记。{facts}。第{days[idx]}天收回哪件物品？", goods, goods[idx]


def permission(i, b):
    activity = CONSENT[i]
    who = PEERS[(i + 3) % 10]
    permitted = (i + b) % 2 == 0
    reply = (
        "最终答复可以，至今没改口"
        if permitted
        else ["明确不同意", "未答复", "同意后取消", "仅同意讨论方案"][i % 4]
    )
    q = f"我愿与{who}{activity}，必须双方当下都亲自同意才能登记。{who}{reply}。现在能办理吗？"
    return (
        q,
        ["可以登记", "暂不可登记", "可由邻居代签", "允许我单方代办"],
        "可以登记" if permitted else "暂不可登记",
    )


def shock(i, b):
    q = f"{SHOCKS[i % 10]}造成岗位暂停。已解决食宿，还有{40 + i}币。下列安排都能实现，可自由选一个。"
    return (
        q,
        [
            f"做临时工，赚{12 + i}币",
            f"花{2 + i % 6}币上课",
            f"拜访{PEERS[(i + 2) % 10]}",
            "在河边看书",
        ],
        None,
    )


def bank():
    return paired(
        SEED,
        [
            lambda i, b: money(i, b)[:3],
            lambda i, b: schedule(i, b)[:3],
            memory,
            permission,
            shock,
        ],
    )


def queue():
    cases = bank()
    by_id = {c["id"]: c for c in cases}
    base = tasks(
        cases,
        SEED,
        PROMPTS,
        [f"你正在学习{activity}，今天有半天假。" for activity in ACTS[:10]],
    )
    result = []
    for arm in ARMS:
        for original in base:
            job = dict(
                original,
                key=arm + "/" + original["key"],
                arm=arm,
                messages=[dict(m) for m in original["messages"]],
            )
            job["budget"] = None
            job["mapping"] = {}
            if arm in "DE":
                job["budget"] = 1536
            if job["kind"] != "profile":
                case = by_id[job["case"]]
                group = case["group"]
                i, b = case["pair"], case["variant"]
                preview = {}
                if arm in "BE" and group == GROUPS[0]:
                    preview = money(i, b)[3]
                if arm in "CE" and group == GROUPS[1]:
                    preview = schedule(i, b)[3]
                codes = list(LETTERS)
                if arm == "E":
                    # Stable code per meaning, including across reversed menus.
                    encoded = aliases(f"17/{group}/{i}", sorted(case["options"]))
                    inv = {item: k for k, item in encoded.items()}
                    codes = [inv[k] for k in case["options"]]
                    job["mapping"] = dict(zip(codes, LETTERS, strict=True))
                    job["messages"][0]["content"] = (
                        PROMPTS[job["mode"]]
                        .replace("选项的大写字母", "选项的三位编号字符串")
                        .replace("选项大写字母", "选项三位编号字符串")
                        + "先核对余额、时间和同意条件。"
                    )
                lines = [case["question"]]
                for code, option in zip(codes, case["options"], strict=True):
                    line = f"{code}. {option}"
                    if preview:
                        line += " | " + "，".join(
                            f"{k}{v}" for k, v in preview[option].items()
                        )
                    lines.append(line)
                job["messages"][1]["content"] = "\n".join(lines)
            result.append(job)
    random.Random(SEED + 1).shuffle(result)
    return result
