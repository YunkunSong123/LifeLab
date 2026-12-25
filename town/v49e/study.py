"""Register Qwen transport per decision window and preserve the original receipt history."""

import hashlib
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import patch

from .. import launch29, launch30, launch40, policy, server
from ..v48c.recovery import read_only
from ..v49b import study as archive
from ..v49c import transport
from ..v49c.limits import QWEN, SCHEDULE
from ..v49d import study as parent
from ..v49d.pace import QwenPace
from . import feather, probe

ROOT = parent.ROOT
FOLDER = ROOT / "runs/formal49e"
OUTPUT = ROOT / "output/occupation49e"
REGISTRATION = ROOT / "plan/formal49e.json"
MANIFEST = "f0d74dd5b248be1baf312c394aa417d9b7c2b60204174676ee7932733676cd64"
LIMIT = 1000
ANCESTORS = (*parent.ANCESTORS, parent.FOLDER)


class ChannelPace(QwenPace):
    """Retain a committed deadline, without transferring SiliconFlow's slow rate."""

    def restore(self, recent, wall, now):
        super().restore(recent, wall, now)
        if recent and server.unpack(recent[2]).get("provider") == "SiliconFlow":
            self.interval = SCHEDULE["qwenInitialSeconds"]
            self.successes = 0
            self.recovering = False


def budget(spec):
    with patch.object(launch30, "TOTAL", spec["combinedLimit"]):
        return launch40.budget(spec)


def window(key):
    return "/".join(key.split("/", 4)[:4])


def transition(db):
    days = dict(db.execute("SELECT id,max(day) FROM frames GROUP BY id"))
    if days[2] or not 323 <= days[1] < 1080:
        raise ValueError("只支持世界一的未完成阶段")
    day = days[1] + 1
    existing = db.execute(
        "SELECT k,model FROM calls WHERE k GLOB ?", (f"210801/{day}/*",)
    ).fetchall()
    windows = sorted({window(key) for key, model in existing if model == QWEN})
    count, done, spent = db.execute(
        "SELECT count(*),count(reply),sum(fee) FROM calls"
    ).fetchone()
    if count != done:
        raise ValueError("有在途请求，暂不切换")
    return {
        "stage": parent.FOLDER.name,
        "closedDays": {"210801": days[1], "210802": 0},
        "importedCalls": count,
        "includedInLedger": round(spent, 10),
        "unfinishedDayCalls": len(existing),
        "legacyWindows": windows,
    }


def specification(plan, boundary, verification):
    spec = parent.candidate(plan)
    if (
        policy.fingerprint(spec) != MANIFEST
        or launch29.read(parent.REGISTRATION) != spec
    ):
        raise ValueError("0.49d 记录或配置发生变化")
    spec.update(stage=FOLDER.name, predecessor=MANIFEST, combinedLimit=LIMIT)
    spec["continuation49e"] = boundary
    spec["validation49e"] = verification
    spec["previousSpend"]["probe49e"] = verification["feeCNY"]
    spec["endpoints"][feather.SERVICE] = feather.ENDPOINT
    spec["models"] = [
        feather.route_for(r) if r["model"] == QWEN else r for r in spec["models"]
    ]
    if not boundary["includedInLedger"] < budget(spec):
        raise ValueError("累计预算不足")
    for path in sorted(Path(__file__).parent.glob("*.py")):
        spec["source"][f"v49e/{path.stem}"] = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
    return spec


def candidate(plan):
    if not (parent.FOLDER / "PAUSE").is_file():
        raise ValueError("请先在无在途请求时封存正式 0.49d")
    with read_only(parent.FOLDER) as db:
        boundary = transition(db)
    boundary["database"] = launch40.database_hash(parent.FOLDER)
    old = launch29.read(parent.REGISTRATION)
    launch40.verify_archive(parent.FOLDER / "town-source.zip", old)
    ledger = launch40.ledger(
        parent.FOLDER, old, {1: boundary["closedDays"]["210801"], 2: 0}
    )
    if ledger != (boundary["importedCalls"], boundary["includedInLedger"]):
        raise ValueError("原账本费用或回执有误")
    return specification(plan, boundary, probe.proof())


@contextmanager
def storage():
    with (
        patch.object(archive.parent, "FOLDER", parent.FOLDER),
        patch.multiple(
            archive,
            FOLDER=FOLDER,
            REGISTRATION=REGISTRATION,
            OUTPUT=OUTPUT,
            runtime=partial(archive.runtime, folder=FOLDER),
        ),
    ):
        yield


@contextmanager
def routing(boundary):
    original = transport.PacedMeter.route_for
    old_windows = frozenset(boundary["legacyWindows"])

    def select(meter, key, model, messages):
        route = original(meter, key, model, messages)
        if model != QWEN:
            return route
        seed, day, _ = key.split("/", 2)
        if int(day) <= boundary["closedDays"][seed] or window(key) in old_windows:
            # Keep every page and retry in the same window on the original host.
            legacy = dict(
                route, service="SiliconFlow", input=0, output=0, currency="CNY"
            )
            legacy.pop("provider", None)
            return legacy
        return feather.route_for(route)

    with patch.object(transport.PacedMeter, "route_for", select), feather.protocol():
        yield


@contextmanager
def runtime(spec, folder=FOLDER):
    with (
        patch.object(launch30, "TOTAL", spec["combinedLimit"]),
        patch.multiple(parent, REGISTRATION=REGISTRATION, OUTPUT=OUTPUT),
        parent.runtime(spec, folder),
        patch.object(transport, "Pace", ChannelPace),
        routing(spec["continuation49e"]),
    ):
        yield
