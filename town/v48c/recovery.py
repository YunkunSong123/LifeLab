"""Rebuild from receipts only. No state or decisions are transplanted into a new run."""

import hashlib
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import patch

from .. import launch21, launch29, launch40, launch44, meter21, policy, server
from ..v45 import layout
from ..v48 import study
from ..v48b import __main__ as prior
from . import market

STOPPED = prior.TRIAL
MANIFEST = "unavailable-in-offline-distribution"
DATABASE = "unavailable-in-offline-distribution"
TRIAL = STOPPED.with_name("probe44_position48c")
FOLDER = prior.FOLDER.with_name("formal48c")
REGISTRATION = prior.REGISTRATION.with_name("formal48c.json")
OUTPUT = prior.OUTPUT.with_name("position48c")
EXCLUDED = f"{STOPPED.name}.changedRetries"
original_dispatch = launch44.dispatch


def read_only(folder):
    return closing(sqlite3.connect((folder / "study.sqlite").as_uri() + "?mode=ro", uri=True))


def source_calls():
    raise RuntimeError("Historical run unavailable in the offline distribution")


def candidate(plan):
    raise RuntimeError("Historical run unavailable in the offline distribution")


def allowance(spec):
    return round(prior.allowance(spec) - spec["previousSpend"].get(EXCLUDED, 0), 10)


def preload(folder, trial):
    if trial["stage"] not in (TRIAL.name, "offline44") or trial["seed"] != 210801:
        raise ValueError("仅允许在指定的三日短试中复用回执")
    rows = source_calls()
    with launch21.exclusive(folder):
        if (folder / "PAUSE").exists() or (folder / "summary.json").exists():
            raise ValueError("短试已停止或已完成")
        journal = meter21.Journal(folder / "study.sqlite", trial)
        with closing(journal.db) as db:
            if not db.execute("SELECT 1 FROM calls LIMIT 1").fetchone():
                if db.execute("SELECT 1 FROM frames LIMIT 1").fetchone():
                    raise ValueError("已有存档但没有回执")
                with db:
                    db.executemany("INSERT INTO calls VALUES(?,?,?,?,?,?,?)", rows)
            for row in rows:
                if db.execute("SELECT * FROM calls WHERE k=?", (row[0],)).fetchone() != row:
                    raise ValueError("复用回执不一致 " + row[0])


def verify_prefix(folder):
    # Check equality after re-simulation, ignoring dictionary insertion order.
    with read_only(STOPPED) as before, read_only(folder) as after:
        for day in range(3):
            sql = "SELECT model,log,surveys FROM frames JOIN decisions USING(id,day) WHERE id=1 AND day=?"
            old = before.execute(sql, (day,)).fetchone()
            new = after.execute(sql, (day,)).fetchone()
            if (
                not old
                or not new
                or any(server.unpack(a) != server.unpack(b) for a, b in zip(old, new, strict=True))
            ):
                raise ValueError(f"复用回执后第 {day} 日的状态、决策或问卷有变化")
        for row in source_calls():
            if after.execute("SELECT * FROM calls WHERE k=?", (row[0],)).fetchone() != row:
                raise ValueError("重放后原始回执变化 " + row[0])


def dispatch(plan, spec, folder, *, simulator=None):
    if folder == TRIAL:
        preload(folder, spec)
    original_dispatch(plan, spec, folder, simulator=simulator)
    if folder == TRIAL:
        verify_prefix(folder)


@contextmanager
def version():
    original_verify = study.verify_trial

    def verify(trial):
        verify_prefix(TRIAL)
        return original_verify(trial)

    with (
        prior.version(),
        patch.object(layout, "question", market.question),
        patch.object(launch44, "remaining_trial_budget", allowance),
        patch.object(launch44, "dispatch", dispatch),
        patch.multiple(
            study,
            candidate=candidate,
            FOLDER=FOLDER,
            TRIAL=TRIAL,
            REGISTRATION=REGISTRATION,
            OUTPUT=OUTPUT,
            verify_trial=verify,
        ),
    ):
        yield
