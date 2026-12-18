"""Durable, per-attempt metering and crash-safe replay for one study."""

import math
import sqlite3
import time
from threading import Event, RLock

from . import routes16, screen16, server
from .policy import encode, fingerprint


def reserve(route, exchange):
    # For provider-default output, hold a conservative allowance without
    # putting an application length cap in the request.
    return routes16.estimate(
        route, exchange, route.get("input_reserve", 4096), route.get("max_tokens", 256)
    )


class Journal:
    def __init__(self, path, manifest):
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS meta(id INTEGER PRIMARY KEY, spec TEXT);
            CREATE TABLE IF NOT EXISTS calls(k TEXT PRIMARY KEY,model TEXT,digest TEXT,fee REAL,reply BLOB,started REAL,elapsed REAL);
            CREATE TABLE IF NOT EXISTS frames(id INTEGER,day INTEGER,model BLOB,stats TEXT,PRIMARY KEY(id,day));
            CREATE TABLE IF NOT EXISTS worlds(id INTEGER PRIMARY KEY,parent INTEGER,origin INTEGER,seed INTEGER);
            CREATE TABLE IF NOT EXISTS decisions(id INTEGER,day INTEGER,log BLOB,surveys BLOB,PRIMARY KEY(id,day));
        """)
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO meta VALUES(1,?)", (encode(manifest),)
            )
        if self.db.execute("SELECT spec FROM meta").fetchone()[0] != encode(manifest):
            self.db.close()
            raise ValueError("模型、分配、程序或世界条件发生变更，不能续跑")
        if self.db.execute(
            "SELECT 1 FROM calls WHERE reply IS NULL LIMIT 1"
        ).fetchone():
            self.db.close()
            raise ValueError("存在回执未知的请求，需人工核对，禁止重发")

    def checkpoint(self, i, w, log, surveys):
        w["history"].clear()
        with self.db:
            if not w["day"]:
                self.db.execute("INSERT INTO worlds VALUES(?,NULL,0,?)", (i, w["seed"]))
            server.Archive.frame(self, i, w)
            self.db.execute(
                "INSERT INTO decisions VALUES(?,?,?,?)",
                (i, w["day"], server.pack(log), server.pack(surveys)),
            )

    def latest(self, i):
        row = self.db.execute(
            "SELECT model FROM frames WHERE id=? ORDER BY day DESC LIMIT 1", (i,)
        ).fetchone()
        return server.unpack(row[0]) if row else None


class Meter:
    def __init__(self, journal, plan, limit, submit, offline=False):
        if not math.isfinite(limit) or limit <= 0:
            raise ValueError("预算须为有限正数")
        self.lock = RLock()
        self.stop = Event()
        self.db = journal.db
        self.routes = {r["model"]: r for r in plan["models"]}
        self.limit = limit
        self.exchange = plan["exchange_assumption"]
        self.spent = self.db.execute(
            "SELECT coalesce(sum(fee),0) FROM calls"
        ).fetchone()[0]
        self.next = {}
        self.consecutive = {}
        self.submit = submit
        self.offline = offline
        self.error = None

    def fail(self, reason):
        self.error = self.error or reason
        self.stop.set()
        raise ValueError(self.error)

    def route_for(self, key, model, messages):
        return self.routes[model]

    def __call__(self, key, model, messages):
        route = self.route_for(key, model, messages)
        body = routes16.payload(route, messages)
        digest = fingerprint(body)
        hold = reserve(route, self.exchange)
        with self.lock:
            hit = self.db.execute(
                "SELECT digest,reply FROM calls WHERE k=?", (key,)
            ).fetchone()
            if hit:
                if hit[0] != digest or hit[1] is None:
                    self.fail("请求变更或回执缺失")
                return self.result(route, server.unpack(hit[1]))
            now = time.monotonic()
            at = max(now, self.next.get(model, 0))
            self.next[model] = at + (
                0
                if self.offline
                else 0.42
                if route["service"] == "SiliconFlow"
                else 0.18
            )
        self.stop.wait(at - now)
        with self.lock, self.db:
            if self.stop.is_set():
                raise ValueError(self.error)
            if self.db.execute("SELECT 1 FROM calls WHERE k=?", (key,)).fetchone():
                self.fail("同一窗口重复派发")
            if self.spent + hold > self.limit:
                self.fail("累计费用与在途预留已到预算保护线")
            self.db.execute(
                "INSERT INTO calls VALUES(?,?,?,?,NULL,?,NULL)",
                (key, model, digest, hold, time.time()),
            )
            self.spent += hold
        start = time.monotonic()
        try:
            call = self.submit(route, body)
        except Exception:
            self.fail("请求意外中断，核对在途记录")
        elapsed = time.monotonic() - start
        fee = screen16.charge(route, call, self.exchange, reserve)
        with self.lock:
            with self.db:
                self.db.execute(
                    "UPDATE calls SET fee=?,reply=?,elapsed=? WHERE k=?",
                    (fee, server.pack(call), elapsed, key),
                )
            self.spent += fee - hold
            if call.get("error"):
                self.consecutive[model] = self.consecutive.get(model, 0) + 1
                if call.get("error") == "HTTP 429":
                    self.next[model] = time.monotonic() + 65
                if self.consecutive[model] >= 3:
                    self.fail("同一模型连续传输失败，请检查服务后续跑")
            else:
                self.consecutive[model] = 0
            if self.spent > self.limit:
                self.fail("实际费用超出保护线")
            return self.result(route, call)

    def result(self, route, call):
        try:
            screen16.audit_call(
                route, call, input_limit=route.get("input_reserve", 4096)
            )
        except ValueError as exc:
            self.fail(str(exc))
        if call.get("error"):
            raise ConnectionError(call["error"])
        if call.get("finish") == "length" or call.get("refusal"):
            return None
        return call.get("raw")
