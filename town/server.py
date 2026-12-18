"""Loopback-only viewer. A day commits in a single SQLite transaction."""

import csv
import io
import json
import sqlite3
import threading
import webbrowser
import zlib
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .engine import DEFAULTS, advance, create, friends, stats
from .shocks import SCENARIOS

ROOT = Path(__file__).resolve().parent
PORT = 8772
DATABASE = "town-12.sqlite"
ADDR = f"127.0.0.1:{PORT}"
LOCK = threading.Lock()


def pack(obj):
    return zlib.compress(
        json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode(), 1
    )


def unpack(blob):
    return json.loads(zlib.decompress(blob))


def meal_summary(w):
    """A closed day's food access, excluding births after the market."""
    if not w["day"] or w.get("minute", 1440) != 1440:
        return None
    result = {}
    for group, adult in (("adult", True), ("child", False)):
        counts = [
            p["meals"]
            for p in w["people"]
            if p["alive"] and p["born"] < w["day"] and (p["age"] >= 18) == adult
        ]
        result[group] = dict(
            n=len(counts), zero=counts.count(0), gap=sum(max(0, 3 - n) for n in counts)
        )
    return result


def development_summary(w):
    values = {}
    if w["day"] and w.get("minute", 1440) == 1440:
        people = [p for p in w["people"] if p["alive"] and p["born"] < w["day"]]
        health = [p["nutrition_health"] for p in people if "nutrition_health" in p]
        if health and w["cfg"].get("nutrition_health"):
            values["healthMean"] = round(sum(health) / len(health), 2)
            values["healthLow"] = sum(v < 80 for v in health)
        kids = [
            p
            for p in people
            if p["age"] < 18 and "school_minutes" in p and "readiness" in p
        ]
        if kids and w["cfg"].get("child_growth"):
            values["support"] = round(sum(p["readiness"] for p in kids) / len(kids), 2)
            values["lessons"] = sum(p["school_minutes"] for p in kids)
            values["care"] = sum(p["care_minutes"] for p in kids)
    return values


POLICY_DEFAULTS = {
    **DEFAULTS,
    "recovery_percent": 100,
    "reserve_food": False,
    "adaptive_reserve": False,
    "nutrition_health": False,
    "child_growth": False,
    "reserve_capacity": 0,
    "civic": True,
}


def validate(cfg):
    for k, v in cfg.items():
        if k not in POLICY_DEFAULTS or type(v) != type(POLICY_DEFAULTS[k]):
            raise ValueError("无效配置")
        if k == "scenario" and v not in ("none", *SCENARIOS):
            raise ValueError("无效冲击")
        if k == "compute" and v not in ("off", "paid", "universal"):
            raise ValueError("算力政策错误")
        if (
            type(v) == int
            and v
            not in dict(
                year=range(12, 361),
                event_rate=range(101),
                recovery_percent=range(101),
                reserve_capacity=range(201),
                seats=range(201),
                shock_day=range(1, 100001),
                sick_pay=range(51),
                work_limit=range(4, 11),
                guarantee=range(51),
                term=range(1, 61),
                tax=range(81),
                care=range(501),
                capital=range(50, 501),
            )[k]
        ):
            raise ValueError("参数超出范围")


class Archive:
    def __init__(self, path, historical=False):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS worlds(id INTEGER PRIMARY KEY,parent INTEGER,origin INTEGER,seed INTEGER);
        CREATE TABLE IF NOT EXISTS frames(id INTEGER,day INTEGER,model BLOB,stats TEXT,PRIMARY KEY(id,day));
        """)
        if not self.db.execute("SELECT 1 FROM worlds LIMIT 1").fetchone():
            from .engine import legacy

            self.add(legacy() if historical else create())

    def frame(self, i, w):
        self.db.execute(
            "INSERT INTO frames VALUES(?,?,?,?)",
            (i, w["day"], pack(w), json.dumps(stats(w))),
        )

    def add(self, w, parent=None):
        with self.db:
            i = self.db.execute(
                "INSERT INTO worlds(parent,origin,seed) VALUES(?,?,?)",
                (parent, w["day"], w["seed"]),
            ).lastrowid
            self.frame(i, w)
        return i

    def last(self, i):
        return self.db.execute(
            "SELECT max(day) FROM frames WHERE id=?", (i,)
        ).fetchone()[0]

    def get(self, i, day):
        row = self.db.execute(
            "SELECT model FROM frames WHERE id=? AND day=?", (i, day)
        ).fetchone()
        if not row:
            raise ValueError("找不到该快照")
        return unpack(row[0])

    def step(self, i, day, n):
        if not 1 <= n <= 30 or self.last(i) != day:
            raise ValueError("历史已保留，请返回最新一天或从此处分支")
        w = self.get(i, day)
        with self.db:
            for _ in range(n):
                advance(w)
                w["history"].clear()
                self.frame(i, w)
        return w

    def history(self, i):
        return [
            json.loads(x[0])
            for x in self.db.execute(
                "SELECT stats FROM frames WHERE id=? ORDER BY day", (i,)
            )
        ]

    def snapshot(self, i, day, minute=1440):
        if minute == 1440:
            return self.get(i, day)
        w = self.get(i, day - 1)
        return advance(w, minute)

    def view(self, data):
        i = int(
            data.get("id")
            or self.db.execute("SELECT max(id) FROM worlds").fetchone()[0]
        )
        day = int(data.get("day", self.last(i)))
        action = data.get("action")
        if action in ("new", "fork"):
            cfg = data["cfg"]
            validate(cfg)
            if action == "new":
                cfg["civic"] = True
            if cfg.get("civic") and cfg.get("learning"):
                raise ValueError("新世界关闭角色反馈")
            parent = None
            if action == "new":
                n = int(data["n"])
                if not 8 <= n <= 200:
                    raise ValueError("初始人口须在 8 至 200 之间")
                w = create(n, int(data["seed"]), cfg)
            else:
                w = self.get(i, day)
                if w["cfg"]["year"] != cfg.get("year", w["cfg"]["year"]):
                    raise ValueError("分支不允许更改年长")
                if (
                    cfg.get("civic", False) != w["cfg"].get("civic", False)
                    and "civic" in cfg
                ):
                    raise ValueError("历史版本不得原地切换，请新建世界")
                if w["cfg"].get("civic") and cfg.get("learning"):
                    raise ValueError("新世界关闭角色反馈")
                w.pop("demo12", None)
                w["cfg"].update(cfg)
                parent = i
            if w["cfg"].get("adaptive_reserve") and not w["cfg"].get("reserve_food"):
                raise ValueError("按需补库需要启用跨日储备")
            i = self.add(w, parent)
        elif action == "step":
            w = self.step(i, day, int(data.get("count", 1)))
        else:
            w = self.snapshot(i, day, int(data.get("minute", 1440)))
        person = min(len(w["people"]) - 1, max(0, int(data.get("who", 0))))
        rows = []
        for p in w["people"]:
            rows.append(
                {
                    key: p.get(key)
                    for key in (
                        "id",
                        "name",
                        "age",
                        "alive",
                        "cash",
                        "job",
                        "loan",
                        "outer",
                        "away",
                        "upgraded",
                        "lines",
                        "greenAssigned",
                        "pensioner",
                        "displaced",
                        "returned",
                        "sick",
                        "incubating",
                        "role",
                        "plan",
                        "worker",
                        "tool",
                        "partner",
                        "welfare",
                        "mood",
                        "site",
                    )
                }
                | {"friends": friends(w, p)}
            )
        history = self.history(i)
        now = w["day"]
        last = history[-1]["day"]
        minute = w.get("minute", 1440)
        if minute < 1440:
            history = [h for h in history if h["day"] < now] + [stats(w)]
        selected = w["people"][person]
        from .observer import metrics, portrait

        parent = self.db.execute(
            "SELECT parent FROM worlds WHERE id=?", (i,)
        ).fetchone()[0]
        reference = self.history(parent) if parent else []
        worlds = self.db.execute(
            "SELECT id,parent,origin,seed FROM worlds ORDER BY id DESC"
        ).fetchall()
        return dict(
            id=i,
            day=now,
            last=last,
            minute=minute,
            worlds=worlds,
            labels=self.labels(),
            parent=parent,
            reference=reference if minute == 1440 else [],
            history=[h for h in history if h["day"] <= now],
            people=rows,
            person=selected,
            cfg=w["cfg"],
            seed=w["seed"],
            market=w.get("market", {}),
            sectors=w.get("industry", {}),
            treasury=w.get("fiscal", {}) if minute == 1440 else {},
            survey=metrics(w) if w["cfg"].get("civic") and minute == 1440 else {},
            portrait=portrait(selected),
            membership=w.get("clubs", {}).get(selected.get("club")),
            meals=meal_summary(w),
            development=development_summary(w),
            fund=w["fund"],
            regimes=w.get("regimes", {}),
            scenarios={k: v[:3] for k, v in SCENARIOS.items()},
            reform=w.get("reform_day"),
            shock=w.get("shock"),
            events=w["events"],
            total=w["total"],
            initial=w["initial"],
        )

    def labels(self):
        labels = {}
        if not hasattr(self, "world_labels"):
            self.world_labels = {}
        for i, first in self.db.execute("SELECT id,origin FROM worlds"):
            if i not in self.world_labels:
                origin = self.get(i, first)
                cfg = origin["cfg"]
                name = cfg["scenario"]
                label = (
                    SCENARIOS[name][0]
                    if name != "none"
                    else "随机事件"
                    if cfg["event_rate"]
                    else "无随机事件"
                )
                if name == "automation":
                    label += f" · {cfg['seats']}席"
                if name == "wave":
                    label += f" · 补助{cfg['sick_pay']}"
                if cfg.get("flex_start"):
                    label += " · 错峰"
                if origin.get("demo12") == "control" and first == 720:
                    label += " · 第三年对照"
                if cfg.get("nutrition_health"):
                    label += " · 营养反馈"
                if cfg.get("child_growth"):
                    label += " · 儿童成长"
                if cfg.get("reserve_food"):
                    limit = min(
                        cfg.get("reserve_capacity") or origin["initial"],
                        origin["initial"],
                    )
                    label += f" · {'按需' if cfg.get('adaptive_reserve') else '固定'}储备{limit}份（回收{cfg.get('recovery_percent', 100)}%）"
                elif cfg.get("recover_food"):
                    label += f" · 余货回收 {cfg.get('recovery_percent', 100)}%"
                if cfg.get("joint_food"):
                    label += " · 合付"
                if cfg.get("family_supper"):
                    label += " · 分餐"
                if cfg.get("rotate_care"):
                    label += " · 轮换照护"
                elif cfg.get("coordinate_care"):
                    label += " · 协调照护"
                label = ("共同规则 · " if cfg.get("civic") else "历史 · ") + label
                self.world_labels[i] = label
            labels[i] = self.world_labels[i]
        return labels

    def export(self, i):
        out = io.StringIO()
        rows = self.history(i)
        writer = csv.DictWriter(out, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
        return out.getvalue().encode("utf-8-sig")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, body, mime="application/json; charset=utf-8", status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/favicon.ico":
            return self.send(b"", "image/x-icon", 204)
        if self.headers.get("Host") != ADDR:
            return self.send_error(403)
        url = urlsplit(self.path)
        static = {
            "/": "index.html",
            "/app.js": "app.js",
            "/time.js": "time.js",
            "/style.css": "style.css",
            "/map.js": "map.js",
        }
        if url.path in static:
            name = static[url.path]
            mime = {"js": "text/javascript", "html": "text/html", "css": "text/css"}[
                name.split(".")[-1]
            ]
            self.send((ROOT / "web" / name).read_bytes(), mime + "; charset=utf-8")
            return
        try:
            args = {k: int(v[0]) for k, v in parse_qs(url.query).items()}
            with LOCK:
                if url.path == "/history.csv":
                    return self.send(self.server.archive.export(args["id"]), "text/csv")
                if url.path == "/snapshot.json":
                    return self.send(
                        json.dumps(
                            self.server.archive.snapshot(
                                args["id"], args["day"], args.get("minute", 1440)
                            ),
                            ensure_ascii=False,
                        ).encode()
                    )
            self.send_error(404)
        except (KeyError, ValueError, IndexError):
            self.send_error(400)

    def do_POST(self):
        if (
            self.path != "/api"
            or self.headers.get("Host") != ADDR
            or self.headers.get("Origin") != "http://" + ADDR
        ):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if size > 10000:
                raise ValueError("请求过大")
            args = json.loads(self.rfile.read(size))
            with LOCK:
                view = self.server.archive.view(args)
            self.send(json.dumps(view, ensure_ascii=False).encode())
        except (ValueError, KeyError, TypeError, IndexError, OverflowError) as e:
            self.send(json.dumps({"error": str(e)}).encode(), status=400)


def main():
    import sys

    url = "http://" + ADDR
    folder = ROOT.parent / "runs"
    folder.mkdir(exist_ok=True)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        if "--open" in sys.argv:
            webbrowser.open(url)
            return
        raise SystemExit("端口已被使用，请检查已启动的控制台")
    server.archive = Archive(folder / DATABASE)
    print("LifeLab", url, flush=True)
    if "--open" in sys.argv:
        webbrowser.open(url)
    with closing(server.archive.db), server:
        server.serve_forever()


if __name__ == "__main__":
    main()
