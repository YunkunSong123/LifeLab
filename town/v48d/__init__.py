"""Isolated single-invitation retry candidate. No changes to the registered study."""

from contextlib import contextmanager
from unittest.mock import patch

from .. import policy, reply39


def answer_rows(obs, page):
    actor = str(page[0]["编号"])
    return [
        (label, policy.encode({actor: int(code)}))
        for code, label in reply39.reply_codes(obs, page).items()
    ]


@contextmanager
def single_invitation_retries():
    original = reply39.prompt

    def prompt(obs, page, attempt):
        messages = original(obs, page, attempt)
        if attempt == 1 or len(page) != 1 or not obs.get("编号选择44"):
            return messages
        lines = [f"{label}  {answer}" for label, answer in answer_rows(obs, page)]
        messages[1]["content"] += (
            f"\n本页只有一位邀约人，编号为 {page[0]['编号']}。"
            "请按自己的意愿选一行，只复制该行完整的 JSON 对象。\n"
            + "\n".join(lines)
            + "\n空对象 {} 仍表示暂缓。"
        )
        return messages

    with patch.object(reply39, "prompt", prompt):
        yield
