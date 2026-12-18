"""Small offline social menus used by decision and authorization tests."""

from town import policy, social30


def social_case():
    recipient = "夏远山#4"
    target = "accept:20-6"
    mapping = {"103": "pass", "220": "mail", "654": "pledgeCash", "735": target}
    obs = {
        "日": 21,
        "本人": "林晴#0",
        "现金": 100,
        "提示": social30.RULES,
        "可选顶层字段及合法值": {"to": [recipient, "叶清和#28"]},
        "选项": [
            {"编号": "103", "行动": "本次不参与"},
            {"编号": "220", "行动": "写信"},
            {"编号": "654", "行动": "承诺明日晚市后赠5币"},
            {"编号": "735", "行动": "接受合作邀请 短片放映"},
        ],
    }
    return {
        "messages": [
            {"role": "system", "content": social30.INSTRUCTION},
            {"role": "user", "content": policy.encode(obs)},
        ],
        "mapping": mapping,
        "recipient": recipient,
        "target": target,
    }
