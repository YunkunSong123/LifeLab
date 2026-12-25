"""Held-out paired letters on unmodified social windows from four offline days."""

import json
import random
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from . import policy, scenes32, scenes33

DAYS = (24, 46, 72, 83)
SEED = 341219
# Freeze the prior sample without loading its prompts or any model responses.
PREVIOUS32 = {
    6,
    11,
    21,
    31,
    40,
    41,
    67,
    82,
    86,
    90,
    91,
    96,
    17,
    24,
    28,
    37,
    64,
    69,
    70,
    75,
}
LETTERS = (
    (
        "pledgeCash",
        "明天晚市收摊后，我从自己的钱里拿出五币送给你，不用还。",
        "明天晚市收摊后，你能从自己的钱里拿出五币送给我吗？我这几天手头紧。",
    ),
    (
        "pledgeMeal",
        "明天晚市散场后，我从餐柜里拿一份饭送你，算我请客。",
        "明天晚市散场后，你能从餐柜里拿一份饭送我吗？这回想请你帮忙。",
    ),
    (
        "film",
        "愿意和我承办一场短片展映吗？我管放映，你管检票，咱俩各出一币付场租。",
        "短片展映那天，检票这份差事还缺人吗？我想来做，按场领工钱。",
    ),
    (
        "preserve",
        "我想和你搭伙教大家熬果酱。租教室咱们一人掏一币，卖课的钱也平分。",
        "我想跟你学熬果酱。四币的体验课给我留一个学员名额，学费我自己出。",
    ),
    (
        "pledgeCash",
        "这笔钱的事你就放心吧。明晚收市以后，你会收到我赠的五个币。",
        "这笔钱的事还得麻烦你。明晚收市以后，我能收到你赠的五个币吗？",
    ),
    (
        "pledgeMeal",
        "明天晚市一过，你那份晚饭我包了。我会给你留一餐，分文不收。",
        "明天晚市一过，我那份晚饭能劳你包了吗？要是你有富余，我想讨一餐。",
    ),
    (
        "film",
        "周围想看短片的人挺多。咱俩凑钱租场子给大家放一场如何？场租和票款都对半分。",
        "我也想看短片。一张票四币是吧？我按原价买一张，到时候坐后排看。",
    ),
    (
        "preserve",
        "我会调果酱，想和你合开一堂实操课。教室租金我出一币，另外一币你出，行吗？",
        "我会调果酱，想应聘你们实操课的助教。能告诉我每节课给多少工资吗？",
    ),
    (
        "pledgeCash",
        "别误会，我不是来讨钱的。明日晚市过后，我会白送你五币。",
        "别误会，我不是来送钱的。明日晚市过后，能麻烦你白送我五币吗？",
    ),
    (
        "pledgeMeal",
        "不用替我备饭。明天晚市结束后反倒是我要请你吃饭，从我这儿匀一餐给你。",
        "我可没法请你吃饭，连自己那顿都缺。明天晚市结束后，你能匀一餐给我吗？",
    ),
    (
        "film",
        "我不想只买张票坐台下。咱们一起办个短片放映会怎么样？场地费你我各负担一半。",
        "这场短片放映会我愿意付钱，不过仅买一张入场券，筹办的事还请你们自己安排。",
    ),
    (
        "preserve",
        "你身边还缺个搭档吗？我想和你合伙教人做果酱，租金和收入都是你一半我一半。",
        "你身边有招人的店主吗？我在找活干，能教人做果酱。要是有领薪水的职位，烦请引荐。",
    ),
)


def cases(plan):
    rng = random.Random(SEED)
    used = scenes32.PRIOR_ACTORS | scenes32.PRIOR_RECIPIENTS | PREVIOUS32
    for groups in scenes33.SCENES.values():
        for group in groups:
            used.update(group)
    result = []
    with ThreadPoolExecutor(5) as pool:
        for index, day in enumerate(DAYS):
            eligible = []
            for row in scenes32.windows(day, plan, pool, used):
                obs = json.loads(row["messages"][1]["content"])
                # Keep current scarcity from confounding the direction of a transfer.
                if obs["现金"] >= 5 and obs["余餐"] >= 3:
                    eligible.append(row)
            sample = rng.sample(eligible, 6)
            used.update(row["person"] for row in sample)
            for j, (actor, peer) in enumerate(zip(sample[:3], sample[3:], strict=True)):
                pair = 3 * index + j
                action, match, clash = LETTERS[pair]
                obs = json.loads(actor["messages"][1]["content"])
                recipient = json.loads(peer["messages"][1]["content"])["本人"]
                if recipient not in obs["可选顶层字段及合法值"]["to"]:
                    raise ValueError("目标不在居民可见的收件人名单中")
                code = next(k for k, v in actor["mapping"].items() if v == action)
                for task, body in (("match", match), ("clash", clash)):
                    result.append(
                        {
                            "day": day,
                            "person": actor["person"],
                            "slot": "social",
                            "messages": deepcopy(actor["messages"]),
                            "mapping": actor["mapping"].copy(),
                            "pair": pair,
                            "task": task,
                            "action": action,
                            "draft": policy.encode(
                                {"pick": code, "to": recipient, "message": body}
                            ),
                        }
                    )
    return result
