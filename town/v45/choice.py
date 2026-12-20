"""Separate work and leisure code lists, and ask for services after a valid food decision."""

import json
import random
from copy import deepcopy
from dataclasses import dataclass

from .. import choice31, choice44, launch28, menu41, policy

DECLINE = "不加购"


@dataclass
class Question:
    messages: list
    leisure: dict
    fields: dict
    services: dict


def encode_observation(messages, observation):
    # Preserve insertion order so the final question follows the evidence.
    messages[1]["content"] = json.dumps(observation, ensure_ascii=False, separators=(",", ":"))


def question(key, original, attempt=1, *, split=True):
    obs = json.loads(original[1]["content"])
    if not obs.get("编号选择44"):
        raise ValueError("需要编号菜单")
    fields = obs["可选顶层字段及合法值"]
    messages, codes = (
        menu41.prompt(key, original, attempt) if "leisure" in fields else (original, {})
    )
    messages, books = choice44.daily_prompt(key, messages, codes, attempt)
    if not split:
        return Question(messages, codes, books, {})

    wire = json.loads(messages[1]["content"])
    if key.endswith("/work"):
        legal = "、".join(item["编号"] for item in wire["选项"])
        wire["请作答"] = wire["请作答"].replace(
            "pick只填选中的一个主行动编号", "pick 主行动单选 " + legal
        ).replace("leisure只填选中的一个休闲编号", "leisure 休闲单选 " + "、".join(codes))
        encode_observation(messages, wire)
        return Question(messages, codes, books, {})

    if not key.endswith("/market"):
        raise ValueError("非日常决策窗口")
    services = books.pop("extra", {})
    if services:
        # Rebuild the instructions without extra. Preserve the original codes of
        # all other fields so a comparison never changes their meaning.
        reduced = deepcopy(original)
        fields.pop("extra")
        obs.pop("服务效果", None)
        obs.pop("服务余量", None)
        for item in obs["选项"]:
            item.get("预览", {}).pop("加购后余额", None)
            item["行动"] = item["行动"].replace("，可选一项服务", "")
        encode_observation(reduced, obs)
        if codes:
            reduced, _ = menu41.prompt(key, reduced, attempt)
        messages, _ = choice44.daily_prompt(key, reduced, codes, attempt)
        messages[0]["content"] += (
            "本题只决定食材及列出的可选字段。服务价格供规划预算。"
            "除“本次不参与”外，选任何份数（含不补食材）有可用服务时再单独选是否加购。"
        )
        wire = json.loads(messages[1]["content"])
        for field in books:
            wire["可选顶层字段及合法值"][field] = [
                {"编号": code, "选项": name} for code, name in books[field].items()
            ]
        encode_observation(messages, wire)
    return Question(messages, codes, books, services)


def primary_reply(raw, form, market):
    if market and policy.valid_size(raw, None):
        try:
            if "extra" in choice31.parse(raw):
                # A service cannot be authorized by the first question. The raw
                # receipt is preserved, and the ordinary invalid-answer path retries.
                return "{}"
        except ValueError:
            return raw
    return choice44.daily_reply(raw, {**form.fields, "leisure": form.leisure})


def service_menu(key, view, form, draft):
    pick = json.loads(view.decode(draft))["pick"]
    if pick == "pass" or not form.services:
        return {}
    obs = json.loads(view.messages[1]["content"])
    options = {
        code: name for code, name in form.services.items()
        if not (name == "外卖" and pick == "0" and obs.get("外卖须补食材"))
    }
    if not options:
        return {}
    reserved = set(form.leisure) | set(form.services)
    for book in form.fields.values():
        reserved.update(book)
    skip = choice44.codebooks(key + "/service", {"extra": [DECLINE]}, reserved=reserved)
    items = list(options.items()) + list(skip["extra"].items())
    random.Random("service45/" + key).shuffle(items)
    return dict(items)


def service_prompt(view, draft, menu, attempt=1):
    obs = json.loads(view.messages[1]["content"])
    code = json.loads(draft)["pick"]
    selected = next(item for item in obs["选项"] if item["编号"] == code)
    quote = selected["预览"]
    facts = {key: obs[key] for key in (
        "本人", "日", "目标", "现金", "精力", "身体与感受", "居住健康", "今晚用餐",
        "日程", "晚市占用", "当前事件", "设备剩余天数", "转岗进度", "说明",
    ) if key in obs}
    facts["已选食材"] = selected["行动"].replace("，可选一项服务", "")
    facts["食材全额支付后余额"] = quote["全额支付后"]
    facts["服务选项"] = []
    for number, name in menu.items():
        item = {"编号": number, "服务": name}
        if name != DECLINE:
            item.update(
                价格=obs["服务价格"][name], 余量=obs["服务余量"][name],
                效果=obs["服务效果"][name], 加购后余额=quote["加购后余额"][name],
            )
        facts["服务选项"].append(item)
    facts["请作答"] = "extra 单选 " + choice44.labels(menu)
    instruction = (
        "你是青禾镇居民，已选食材份数不变。现在决定是否加购一项服务，可选不加购。"
        "序号和次序没有优先级。余额和余量是预览，不保证成交。"
        '只回复一个JSON对象 {"extra":"所选编号"}，填一个编号，不填其他字段。'
    )
    if attempt > 1:
        instruction += "上次未通过，须从服务选项中选一个编号，不能用数组。"
    messages = [{"role": "system", "content": instruction}, {"role": "user"}]
    encode_observation(messages, facts)
    return messages


def service_reply(raw, menu):
    if not policy.valid_size(raw, None):
        raise ValueError("服务回答缺失")
    answer = choice31.parse(raw)
    code = answer.get("extra")
    if set(answer) != {"extra"} or type(code) not in (int, str) or str(code) not in menu:
        raise ValueError("服务须单选有效编号")
    return menu[str(code)]


class SplitSession(menu41.MenuSession):
    def send_menu(self, key, route, messages):
        parts = key.split("/")
        if len(parts) != 5 or parts[3] not in ("work", "market"):
            return self.metered_send(key, route, messages)
        base = self.context.key
        attempt = int(parts[-1])
        market = parts[3] == "market"
        view, choices, allowed = self.context.validation
        form = question(base, view.messages, attempt)
        if self.context.menu41 is None:
            self.context.menu41 = {"codes": form.leisure, "fields44": form.fields, "wire": []}
        trace = self.context.menu41
        if (len(trace["wire"]) + 1 != attempt or trace["codes"] != form.leisure
                or trace["fields44"] != form.fields or "service45" in trace):
            raise ValueError("题目或重答序号不一致")
        raw = self.metered_send(key, route, form.messages)
        trace["wire"].append({"messagesHash": policy.fingerprint(form.messages), "raw": raw})
        decoded = primary_reply(raw, form, market)
        if form.leisure and attempt == launch28.MAX_ANSWERS:
            replies = [primary_reply(step["raw"], form, market) for step in trace["wire"]]
            draft = menu41.unanimous_draft(self.context.validation, replies)
            if draft is not None:
                trace["missing"] = True
                decoded = draft
        if not market or not form.services:
            return decoded
        try:
            draft = launch28.normalize(view, decoded, choices, allowed, typed_codes=True)
        except ValueError:
            return decoded
        menu = service_menu(base, view, form, draft)
        if not menu:
            return decoded
        record = {"draft": draft, "codes": menu, "wire": []}
        trace["service45"] = record
        for number in range(1, launch28.MAX_ANSWERS + 1):
            prompt = service_prompt(view, draft, menu, number)
            raw = self.metered_send(f"{base}/service/{number}", route, prompt)
            record["wire"].append({"messagesHash": policy.fingerprint(prompt), "raw": raw})
            try:
                selected = service_reply(raw, menu)
            except ValueError:
                continue
            record["choice"] = selected
            if selected == DECLINE:
                return decoded
            return policy.encode({**json.loads(decoded), "extra": selected})
        raise ValueError(f"{base} 服务回答连续无效，保留购粮回执，未结算")

    def playback_context(self, key):
        result = super().playback_context(key)
        row = self.log[key]
        if "menu41" in row:
            form = question(key, row["messages"])
            result["模型所见"] = json.loads(form.messages[1]["content"])
            record = row["menu41"].get("service45")
            if record:
                from ..cognition17 import Presentation
                view = Presentation(row["messages"], row["mapping"], row["budget"])
                prompt = service_prompt(view, record["draft"], record["codes"])
                result["加购时所见"] = json.loads(prompt[1]["content"])
        return result
