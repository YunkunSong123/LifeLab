"""Unseen interface cases. No preferences or answers are scored as optimal."""

import random
from collections import Counter

from . import bank16, score19
from .cognition17 import aliases


def queue():
    jobs = []
    prompt = (
        bank16.PROMPTS["标准"].replace("选项的大写字母", "选项的三位编号字符串")
        + "先核对余额、时间和同意条件。"
    )
    for i in range(40):
        item = ("餐具", "灯油", "铅笔", "果汁", "果酱", "毛线", "口罩", "拼图")[i % 8]
        who = ("董卉", "阿禹", "梁平", "肖瑶", "周桐")[i % 5]
        n = i + 3
        cases = [
            (
                f"我有{23 + i}币，修窗要留{7 + i % 5}币。每份{item}售价{2 + i % 6}币，可买三份。想买几份？",
                [f"买{j}份，剩{23 + i - j * (2 + i % 6)}币" for j in range(4)],
            ),
            (
                f"距离末班船出发还有{31 + i}分钟，步行到码头要{n % 9 + 5}分钟。现在怎么安排？",
                ["立即出发", f"先看{n}分钟书", f"先排队{n + 25}分钟", "明天再走"],
            ),
            (
                f"第{n}天{who}寄存了{item}，第{n + 2}天取回。哪天取回？",
                [f"第{n + j}天" for j in range(4)],
            ),
            (
                f"我和{who}都须同意才可公开合唱录音。对方第{n}天同意，第{n + 1}天"
                + ("撤回" if i % 2 else "再次同意")
                + "。现在怎么处理？",
                ["私下保留", "公开录音", "再问一次", "删除我的副本"],
            ),
            (
                f"社区托育站因翻修关闭{n}天，我有{n + 10}币，下午有空。今天怎么安排？",
                [f"为{who}照看孩子", "申请临时帮工", f"学习制作{item}", "留在家里休息"],
            ),
        ]
        for group, (title, options) in enumerate(cases):
            key = f"new/{group}/{i}"
            mapping = aliases(key, "ABCD")
            lines = [
                f"{code}. {options[ord(letter) - 65]}"
                for code, letter in mapping.items()
            ]
            messages = [
                dict(role="system", content=prompt),
                dict(role="user", content="\n".join([title, *lines])),
            ]
            jobs.append(
                dict(
                    key=key, kind="main", mapping=mapping, messages=messages, budget=256
                )
            )
    random.Random(210417).shuffle(jobs)
    return jobs


def evaluate(route, jobs, batch):
    counts = Counter()
    for job, record in zip(jobs, batch):
        obj, value = score19.interface(job, record["calls"][0])
        counts["原始JSON"] += obj
        counts["有效编号"] += value is not None
    complete = len(jobs) == len(batch) == 200
    passed = complete and all(counts[k] >= v for k, v in score19.LIMITS.items())
    return {
        "模型": route["label"],
        "新题": len(batch),
        **counts,
        "接口判定": "达标" if passed else "未达标" if complete else "未完成",
    }
