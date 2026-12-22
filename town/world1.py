"""Offline single-world rehearsal with simulated model responses."""

import hashlib
import json
import tempfile
from contextlib import closing, contextmanager
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from . import (
    admit21,
    batch21,
    launch21,
    launch27,
    launch28,
    launch41,
    launch44,
    menu41,
    meter21,
    policy,
    routes16,
)
from .v45.offline import inline_answer
from .v49b import checks
from .v49c.limits import SCHEDULE
from .v49e import feather
from .v49f import transport
from .v49j import concurrency, glm, study

ROOT = launch21.ROOT
FOLDER = ROOT / "runs/world1_49l"
SEED = 210801
LLAMA = "meta-llama/llama-3.1-8b-instruct"
OUTPUT = 16384


def registration():
    spec = json.loads((ROOT / "plan/settings.json").read_bytes())
    if spec["settings"] != launch44.SETTINGS or spec["worldSeeds"][0] != SEED:
        raise ValueError("世界一设置不符")
    seed = str(SEED)
    spec.update(
        stage=FOLDER.name,
        worldSeeds=[SEED],
        combinedLimit=1000,  # Synthetic units for the offline meter.
        previousSpend={},
        assignments={seed: batch21.AgentSession(100, SEED, plan=spec).routes},
        continuation49e={"closedDays": {seed: -1}, "legacyWindows": []},
        continuation49f={"firstDay": {seed: 0}},
        continuation49g={"firstDay": {seed: 0}},
        continuation49j={"closedDays": {seed: -1}},
        transport49c=deepcopy(SCHEDULE),
        parallel49h={},
        llamaOutputTokens=OUTPUT,
        glmWire=glm.WIRE,
        source={
            p.relative_to(ROOT / "town").with_suffix("").as_posix(): hashlib.sha256(
                p.read_bytes()
            ).hexdigest()
            for p in sorted((ROOT / "town").rglob("*.py"))
        },
    )
    concurrency.configure(spec)
    return spec


def remaining(spec):
    return spec["combinedLimit"] - sum(spec["previousSpend"].values())


@contextmanager
def llama_output(spec):
    base_payload = routes16.payload
    base_send = routes16.submit
    expected = next(r for r in spec["models"] if r["model"] == LLAMA)
    approved = dict(expected, input_reserve=routes16.SOCIAL_INPUT)

    def build(route, messages):
        body = base_payload(route, messages)
        if route["model"] == LLAMA:
            body["max_tokens"] = spec["llamaOutputTokens"]
        return body

    def send(route, body, key):
        if route["model"] != LLAMA:
            return base_send(route, body, key)
        if (
            route != approved
            or route["provider"] != "deepinfra/fp8"
            or not body.get("messages")
            or body != build(route, body["messages"])
        ):
            raise ValueError("Llama 请求与登记不符")
        call = transport.post(route, body, key)
        call["llamaOutputTokens"] = body["max_tokens"]
        return call

    with (
        patch.object(routes16, "payload", build),
        patch.object(routes16, "submit", send),
    ):
        yield


def run(folder, spec, days, simulator):
    plan = dict(
        spec,
        exchange_assumption=spec["exchange"],
        models=[dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in spec["models"]],
    )
    with (
        study.runtime(spec, folder),
        patch.object(launch27, "ThreadPoolExecutor", launch28.ThreadPoolExecutor),
        feather.endpoint(),
        llama_output(spec),
        patch.object(admit21, "plan21", return_value=plan),
        menu41.menu_rules(),
        patch.dict(launch21.STAGES, {"formal": ([SEED], days)}),
    ):
        launch28.run(
            plan,
            spec,
            remaining(spec),
            simulator,
            folder=folder,
            session_type=menu41.MenuSession,
            settings=spec["settings"],
            offline=True,
        )


def rehearse(spec):
    def simulate(route, body):
        if body.get("max_tokens") != (OUTPUT if route["model"] == LLAMA else None):
            raise ValueError("输出额度不符")
        text = body["messages"][1]["content"]
        if text.startswith("{") and '"本人账本":' in text and '"今晚用餐":' not in text:
            answer = inline_answer(json.loads(text))
            sample = launch41.offline_reply(route, {"messages": [{}, {"content": ""}]})
            call = dict(sample, raw=policy.encode(answer))
        else:
            call = checks.simulate(route, body)
        if route["service"] == feather.SERVICE:
            call["cost"] = routes16.estimate(route, 1, call["input"], call["output"])
        if glm.active(route):
            call["wireModel49j"] = glm.WIRE
        return call

    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        run(folder, spec, 1, simulate)
        journal = meter21.Journal(folder / "study.sqlite", spec)
        with closing(journal.db):
            if journal.latest(1)["day"] != 1 or journal.latest(2) is not None:
                raise ValueError("首日演练失败")
            count = journal.db.execute("SELECT count(*) FROM calls").fetchone()[0]
            print("离线首日回执", count, flush=True)


if __name__ == "__main__":
    rehearse(registration())
