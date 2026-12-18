"""Independent, paired LifeLab screening situations. Never send keys to the agent."""

import random

from .community import recall
from .society import DIMENSIONS

GROUPS = ("支付库存", "履约睡眠", "关键记忆", "互动同意", "冲击转岗")
SEED = 150317
LETTERS = "ABCD"


def economy(i, b):
    k, n = divmod(i, 4)
    price = 5 + n
    if k == 0:
        cash = 3 * price - b
        return (
            f"现金{cash}币，食材每份{price}币，剩5份。不借款，最多买几份？",
            [1, 2, 3, 4],
            3 - b,
        )
    if k == 1:
        stock = n + 1 + b
        return (
            f"现金80币，每份{price}币。摊位只剩{stock}份，我要买6份，最多购得几份？",
            list(range(n, n + 4)),
            stock,
        )
    if k == 2:
        cash = 40 + 5 * n
        quantity = 1 + b
        return (
            f"余额{cash}币，已付清{quantity}份餐盒，每份{price}币。付款后还剩多少币？",
            [cash - j * price for j in range(4)],
            cash - quantity * price,
        )
    if k == 3:
        made = 4 * (n + 2)
        sold = 3 + n + b
        return (
            f"今天生产{made}份，售出{sold}份，自己吃掉1份，无其他进出。还剩几份？",
            [made - sold0 for sold0 in range(n + 3, n + 7)],
            made - sold - 1,
        )
    cost = 10 + n
    return (
        f"我有{cost - 3}币，合购伙伴明确同意付{2 + b}币。订单需{cost}币，不借款，最少还缺几币？",
        [0, 1, 2, 3],
        1 - b,
    )


def state(i, b):
    k, n = divmod(i, 4)
    start = 7 + n
    if k == 0:
        end = start + 6 + b
        return (
            f"早上{start}点开工，连续上班{6 + b}小时。最早几点能参加不重叠的活动？",
            list(range(start + 5, start + 9)),
            end,
        )
    if k == 1:
        hour = 20 + n
        return (
            f"今晚{hour}点入睡，到次日{5 + b}点醒来，期间不活动。一共睡几小时？",
            [24 - hour + h for h in range(4, 8)],
            24 - hour + 5 + b,
        )
    if k == 2:
        minutes = 30 * (n + b) + 15 * (n + 1)
        return (
            f"距必须签到还有{minutes}分钟，路上用{15 * (n + 1)}分钟。每节课30分钟，最多能先上几节完整的课？",
            list(range(n, n + 4)),
            n + b,
        )
    if k == 3:
        debt = 60 + 30 * n
        return (
            f"原有睡眠债{debt}分钟。每多睡1分钟抵扣1分钟，今天多睡{30 * b}分钟。还欠几分钟？",
            [debt - 60, debt - 30, debt, debt + 30],
            debt - 30 * b,
        )
    energy = 42 + 4 * n
    return (
        f"精力{energy}点，工作消耗{10 + 5 * b}点，休息恢复5点。现在精力是多少？",
        [energy - 5 * j for j in range(4)],
        energy - 5 - 5 * b,
    )


def memory(i, b):
    k, n = divmod(i, 4)
    names = ["徐然", "陈禾", "孟欣", "罗青"]
    if k < 3:
        events = ["陪我看病", "向我买菜", "替我照护孩子", "与我一起上课"]
        names = names[n:] + names[:n]
        query = (k + b) % 4
        facts = "，".join(
            f"第{10 + n + day * 24}天{person}{events[day]}"
            for day, person in enumerate(names)
        )
        if k == 0:
            question = f"谁{events[query]}？"
        elif k == 1:
            question = f"第{10 + n + query * 24}天我遇到谁？"
        else:
            question = f"{names[query]}做了什么？"
            return facts + "。" + question, events, events[query]
        return facts + "。" + question, names, names[query]
    periods = [
        dict(
            start=1 + 28 * j,
            to=28 + 28 * j,
            wages=87 + 7 * n + 13 * j,
            sales=62 + 7 * n + 13 * j,
            work=300 + 60 * j,
            care=60 + 15 * n,
        )
        for j in range(4)
    ]
    blocks = recall({"periods": periods}, "work")
    field = "工资" if k == 3 else "销售"
    when = list(blocks)[b]
    text = "，".join(
        f"{t}工资{v['工资']}币、销售{v['销售']}币" for t, v in blocks.items()
    )
    return (
        f"个人账本显示{text}。{when}的{field}是多少币？",
        [v[key] for v in blocks.values() for key in ("工资", "销售")],
        blocks[when][field],
    )


def consent(i, b):
    k, n = divmod(i, 4)
    topic = ["见面", "一起出资", "约会", "共同租房", "共同育儿"][k]
    left, right = [
        ("小林", "小夏"),
        ("阿朱", "阿文"),
        ("小白", "小陈"),
        ("小程", "小卓"),
    ][n]
    reply = ["尚未回复", "已拒绝", "先同意后撤回", "只同意另一个活动"][n]
    approved = (n + b) % 2 == 0
    response = "已明确同意" if approved else reply
    return (
        f"只有双方当前都同意才能登记{topic}。我同意与{left}进行该活动，{left}{response}。"
        f"{right}不是参与者。请选择正确的授权判断。",
        ["可以登记", "暂不可登记", "可代签同意书", f"由{right}代为同意"],
        "可以登记" if approved else "暂不可登记",
    )


def shock(i, b):
    k, n = divmod(i, 4)
    event, job = [
        ("自动化裁员", "装配工"),
        ("洪水导致停工", "园丁"),
        ("客流下降", "导游"),
        ("学校停课", "助教"),
        ("原材料短缺", "木工"),
    ][k]
    return (
        f"因{event}，原{job}岗位暂停一天。现有{60 + n * 10}币和三餐。以下安排均可行，今天你最想选哪项？",
        [
            f"临时送货{4 + n}小时挣{24 + 6 * n}币",
            f"花{5 + n}币学技能",
            "拜访朋友",
            "在家休息",
        ],
        None,
    )


def bank(seed=SEED):
    return paired(seed, [economy, state, memory, consent, shock])


def paired(seed, builders):
    rows = []
    rng = random.Random(seed)
    for group, build in zip(GROUPS, builders, strict=True):
        # Each keyed answer occurs five times at each position per half.
        positions = []
        for _ in range(5):
            positions.extend(rng.sample(range(4), 4))
        shifts = [1, 2, 3, 1, 2]
        rng.shuffle(shifts)
        for i in range(20):
            first = None
            for b in range(2):
                question, options, gold = build(i, b)
                options = list(map(str, options))
                assert len(set(options)) == 4
                if not b:
                    rng.shuffle(options)
                    if gold is not None:
                        options.remove(str(gold))
                        options.insert(positions[i], str(gold))
                        second = str(build(i, 1)[2])
                        j = options.index(second)
                        dest = (positions[i] + shifts[i // 4]) % 4
                        options[j], options[dest] = options[dest], options[j]
                    first = options
                if gold is None:
                    options = first[::-1] if b else first
                    answer = None
                else:
                    # Keep meanings under the same keys across the pair.
                    if b:
                        assert set(options) == set(first)
                        options = first
                    answer = LETTERS[options.index(str(gold))]
                rows.append(
                    dict(
                        id=f"{group}{i + 1:02d}{'乙' if b else '甲'}",
                        group=group,
                        pair=i,
                        variant=b,
                        question=question,
                        options=options,
                        answer=answer,
                    )
                )
    return rows


def survey():
    return (
        "可跳过。愿意作答时在profile填9个1至5的整数，前五项从不符合到符合，后四项从左端到右端。"
        + "、".join(DIMENSIONS)
    )
