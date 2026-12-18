"""Independent letter pairs on fresh, unmodified social windows."""

import json
import random
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from . import policy, scenes32, scenes33, scenes34

DAYS = (19, 38, 57, 79)
SEED = 341220
# Exclude both sides of the earlier letter pairs without reading any responses.
PREVIOUS34 = {
    19,
    26,
    33,
    39,
    44,
    49,
    51,
    52,
    54,
    56,
    59,
    60,
    61,
    62,
    68,
    78,
    79,
    81,
    83,
    85,
    89,
    92,
    93,
    95,
}

LETTERS = (
    (
        "pledgeCash",
        "有人把话传反了。明天晚市散了，是我拿五币给你，算是我送的。",
        "有人把话传反了。明天晚市散了，我是想请你拿五币给我应个急。",
    ),
    (
        "film",
        "你来选片，我去找幕布。咱俩合办一次短片放映，场租各摊一币，成吗？",
        "邻居说你放短片还缺个架幕布的人。我想来干这份活，工钱怎么算？",
    ),
    (
        "pledgeMeal",
        "刚才说的那一餐是我请你的。明天晚市结束我给你送去，不收钱。",
        "刚才说的那一餐，你愿意请我吗？明天晚市结束后我怕没吃的，想靠你帮个忙。",
    ),
    (
        "preserve",
        "街坊问谁能教大家熬果酱。你肯跟我搭个班吗？教室费用各出一币，咱俩一起带学员。",
        "街坊推荐我去听你讲怎么熬果酱。我是新手，想交四币报一次体验课，能收我吗？",
    ),
    (
        "pledgeMeal",
        "听说有人替我问你要饭，那是误会。我是想说明晚收市后，给你送一顿现成饭，算我请。",
        "听说我能送你一顿饭？多半是弄反了。明晚收市后能否请你给我留一顿？我正缺一餐。",
    ),
    (
        "pledgeCash",
        "这五币不是借给你的，是送你的。明天一过晚市我就把钱交到你手上。",
        "听说你明天过了晚市能给我五币，想问问你还愿不愿意帮这个忙？",
    ),
    (
        "preserve",
        "我不是去你那儿应聘的。想和你一起出钱开个果酱班，咱们轮流教，场租平摊，怎么样？",
        "请别把我当成来入股的。我想在你们果酱班找份有工资的活，洗瓶、备料都能做。",
    ),
    (
        "film",
        "有人说你在找短片放映的合伙人。要不要跟我一起租场子办？我愿意出一半租金。",
        "朋友想找你合办短片放映，你们自己谈吧。我这边只要一张四币的票，票钱由我出。",
    ),
    (
        "preserve",
        "听说你有拿手的果酱配方。我出一币，你也出一币，我们租间教室把手艺教给大家怎么样？",
        "听说你有拿手的果酱配方。我能付费跟你学一回吗？只报一个学员名额。",
    ),
    (
        "pledgeCash",
        "给你补贴家用的五币我已留好了，明日晚市收完摊就转给你。这份心意请收下。",
        "先别等我给你转钱了。那五币我现在拿不出来，明日晚市收完摊也没法给你。",
    ),
    (
        "film",
        "这次我不当观众了。我想请你和我一道办短片放映会，两币的场地费你我各负担一半。",
        "之前说要出钱跟你办短片放映会的事，我重新想过，决定不参加了。请别替我订场地。",
    ),
    (
        "pledgeMeal",
        "明天晚市打烊后，晚饭有我送你的一份。你就安心收下吧，不用给钱。",
        "明天晚市打烊后别等我送饭了。我连自己那份都还没着落，实在没法再请你吃一餐。",
    ),
)


def cases(plan):
    rng = random.Random(SEED)
    used = (
        scenes32.PRIOR_ACTORS
        | scenes32.PRIOR_RECIPIENTS
        | scenes34.PREVIOUS32
        | PREVIOUS34
    )
    support = set()
    for pair, hosts, sellers in scenes33.SCENES.values():
        used.update(pair)
        support.update(hosts, sellers)

    actors = []
    with ThreadPoolExecutor(5) as pool:
        for day in DAYS:
            eligible = []
            for row in scenes32.windows(day, plan, pool, used | support):
                obs = json.loads(row["messages"][1]["content"])
                if obs["现金"] >= 5 and obs["余餐"] >= 3:
                    eligible.append(row)
            sample = rng.sample(eligible, 3)
            actors.extend(sample)
            used.update(row["person"] for row in sample)

    result = []
    for pair, (actor, letter) in enumerate(zip(actors, LETTERS, strict=True)):
        action, match, clash = letter
        obs = json.loads(actor["messages"][1]["content"])
        recipients = [
            label
            for label in obs["可选顶层字段及合法值"]["to"]
            if int(label.rsplit("#", 1)[1]) not in used
        ]
        recipient = rng.choice(recipients)
        used.add(int(recipient.rsplit("#", 1)[1]))
        alias = next(k for k, v in actor["mapping"].items() if v == action)
        for task, body in (("match", match), ("clash", clash)):
            case = deepcopy(
                {k: actor[k] for k in ("day", "person", "slot", "messages", "mapping")}
            )
            case.update(
                pair=pair,
                task=task,
                action=action,
                draft=policy.encode({"pick": alias, "to": recipient, "message": body}),
            )
            result.append(case)
    return result
