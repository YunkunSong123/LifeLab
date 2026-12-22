"""Exercise the real numbered wire format, crash recovery and independent replay offline."""

import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from .. import admit21, launch21, policy
from ..v45 import offline
from ..v48 import study
from ..v48c import recovery
from . import protocol

OUTPUT = launch21.ROOT / "output" / "occupation49"


def candidate():
    raise RuntimeError("Historical run unavailable in the offline distribution")


def verify(seed=210801):
    inline = offline.inline_answer
    menus = {}

    def check_question(obs):
        if "今晚用餐" not in obs:
            key = (obs["日"], obs["本人"])
            offers = [item for item in obs["选项"] if "预计常规自营小时" in item]
            if "工作体验" not in obs or any("常规班估算" not in item for item in offers):
                raise ValueError("工作选项缺少个人负荷或毛利预览")
            menus[key] = len(offers)
        return inline(obs)

    with (
        recovery.version(),
        protocol.careers(),
        patch.object(study, "OUTPUT", OUTPUT),
        patch.object(offline, "inline_answer", check_question),
    ):
        result = study.check_offline(admit21.plan21(), candidate(), seed)
    if not sum(menus.values()):
        raise ValueError("未收到职业选项")
    return {
        "questions": len(menus),
        "previews": sum(menus.values()),
        "simulation": result["simulation"],
        "audit": result["audit"],
    }
