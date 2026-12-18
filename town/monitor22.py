"""Read-only progress and historical snapshots. Never re-simulate a partial day."""

import argparse
import json
import os
import sqlite3
from collections import Counter
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import contact39, crisis29, engine, server
from .launch21 import ROOT, STAGES, location

ADDRESS = "127.0.0.1:8773"
STATUS_STAGES = ("probe38", "probe38b", "formal32", *contact39.STAGES)
EXTRA_STAGES = (
    "compare25",
    "offline25",
    "formal25",
    "formal26",
    "compare27",
    "formal27",
    "formal28",
    "formal29",
    "formal30",
    "formal30b",
    "formal30c",
    "formal31",
    *STATUS_STAGES,
)


def process_alive(pid):
    """Only query the recorded PID. The monitor must never acquire writer.lock."""
    if os.name == "nt":
        import _winapi

        try:
            handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, pid)
        except OSError as exc:
            if exc.winerror == 87:  # ERROR_INVALID_PARAMETER for an absent PID
                return False
            raise
        try:
            return _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_TIMEOUT
        finally:
            _winapi.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def runner_status(folder):
    pid = None
    try:
        value = int((folder / "experiment.pid").read_text("utf-8-sig"))
        if 0 < value <= 0x7FFFFFFF:
            pid = value
    except (OSError, ValueError):
        pass
    if (folder / "summary.json").is_file():
        return pid, "已完成"
    paused = (folder / "PAUSE").is_file()
    if pid is None:
        return None, "未知"
    try:
        alive = process_alive(pid)
    except OSError:
        return pid, "未知"
    if alive:
        return pid, "运行中，已请求暂停" if paused else "运行中"
    return pid, "已暂停" if paused else "无进程"


def latest_social_alert(folder):
    """Keep the latest complete warning even if a new line is still being written."""
    latest = None
    try:
        with (folder / "guard38.jsonl").open("rb") as stream:
            for line in stream:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(record, dict) or not isinstance(
                    record.get("model"), str
                ):
                    continue
                keys = ("day", "world", "missed", "targets")
                if not all(
                    type(record.get(key)) is int and record[key] > 0 for key in keys
                ):
                    continue
                if record["missed"] <= record["targets"]:
                    latest = dict(record, ratio=record["missed"] / record["targets"])
    except OSError:
        pass
    return latest


def paired_day(db, manifest, day):
    from .compare25 import frame
    from .report25 import town_day

    result = []
    for arm, label in enumerate(manifest["arms"], 1):
        world, log = frame(db, arm, day)
        routes = manifest["assignments"][str(world["seed"])]
        counts, _ = town_day(world, log, routes)
        result.append(
            [
                label,
                counts["零餐人日"],
                counts["食材供给"],
                counts["有效需求"],
                f"{counts['主动不参与']} / {counts['有效工作窗口']}",
                f"{counts['选择农业自营']} / {counts['提供农业选项']}",
                counts["系统回退"],
            ]
        )
    return {"day": day, "rows": result}


def daily_life(w, stat, log):
    """Use only the selected day's journal. Count a first shift even for solo work."""
    people = [p for p in w["people"] if p["alive"]]
    day = w["day"]
    graduates = stat["displaced"] - stat["training"]
    waiting = [
        p
        for p in people
        if p.get("displaced")
        and p["training"] >= 3
        and p.get("last_class", 0) < day
        and (not p.get("returned") or p["returned"] == day)
    ]
    offers = sum(f"{w['seed']}/{day}/{p['id']}/work" in log for p in waiting)
    plans = [p["leisure40"] for p in people if p.get("leisure40")]
    chosen = [plan for plan in plans if plan["choice"]]
    tickets = Counter(
        buyer for buyer, _, _, name in w.get("ledger", ()) if name == "演出"
    )
    attended = Counter(
        p["id"]
        for p in people
        for start, end, title, _, category in p.get("plan", ())
        if title == "演出" and category == "休闲" and (start, end) == (1200, 1260)
    )
    return {
        "转岗人数": stat["displaced"],
        "当日参训": sum(p.get("last_class") == day for p in people),
        "已结业": graduates,
        "结业待复工": graduates - stat["reemployed"],
        "当日获工作选项": f"{offers} / {len(waiting)}",
        "当日首次复工": sum(p.get("returned") == day for p in people),
        "已首次复工": stat["reemployed"],
        "可选休闲": len(plans),
        "指定休闲": len(chosen),
        "明确不指定": sum(bool(plan.get("declined")) for plan in plans),
        "未填写": sum(
            not plan["choice"] and not plan.get("declined") for plan in plans
        ),
        "实际参加": sum(plan["minutes"] > 0 for plan in chosen),
        "自选休闲总分钟": sum(plan["minutes"] for plan in chosen),
        "演出购票": tickets.total(),
        "完整观看": attended.total(),
        "票与观看不符": sum(
            tickets[i] != attended[i] for i in tickets.keys() | attended.keys()
        ),
    }


def personal_day(person):
    if not person["alive"]:
        return {}
    result = {}
    if person.get("displaced"):
        result["转岗培训"] = f"{person['training']} / 3 次"
        if person.get("returned"):
            result["首次复工"] = f"第 {person['returned']} 天"
        elif person["training"] >= 3:
            result["首次复工"] = "结业待复工"
    plan = person.get("leisure40")
    result["自选休闲"] = (
        (plan["choice"] or ("不指定" if plan.get("declined") else "未填写"))
        if plan
        else "无选择窗口"
    )
    if plan and plan["choice"]:
        result["自选休闲分钟"] = plan["minutes"]
    result["观看演出分钟"] = sum(
        end - start
        for start, end, title, _, _ in person.get("plan", ())
        if title == "演出"
    )
    return result


def snapshot(db, world=1, day=-1, actor=0):
    manifest = json.loads(db.execute("SELECT spec FROM meta").fetchone()[0])
    n, pending, spent = db.execute(
        "SELECT count(*),count(*)-count(elapsed),coalesce(sum(fee),0) FROM calls"
    ).fetchone()
    worlds = dict(db.execute("SELECT id,max(day) FROM frames GROUP BY id"))
    result = {
        "stage": manifest["stage"],
        "total": manifest["days"],
        "n": n,
        "pending": pending,
        "spent": round(spent, 4),
        "worlds": worlds,
    }
    if manifest["stage"] in STATUS_STAGES:
        filename = db.execute("PRAGMA database_list").fetchone()[2]
        pid, status, alert = None, "未知", None
        if filename:
            folder = Path(filename).parent
            pid, status = runner_status(folder)
            alert = latest_social_alert(folder)
        result.update(experimentPid=pid, runStatus=status, socialAlert=alert)
    if "previousSpend" in manifest:
        result["remaining"] = round(
            manifest["combinedLimit"] - sum(manifest["previousSpend"].values()) - spent,
            4,
        )
        result["limit"] = manifest["combinedLimit"]
    if not worlds:
        return result
    if world not in worlds:
        raise ValueError
    if day == -1:
        day = worlds[world]
    if manifest["stage"] in ("compare25", "offline25", "compare27"):
        result["arms"] = manifest["arms"]
        common_day = min(day, min(worlds.values()))
        if common_day > 0 and len(worlds) == 2:
            result["paired"] = paired_day(db, manifest, common_day)
    row = db.execute(
        "SELECT model FROM frames WHERE id=? AND day=?", (world, day)
    ).fetchone()
    if row is None:
        raise ValueError("找不到快照")
    w = server.unpack(row[0])
    if manifest["stage"] in contact39.STAGES:
        result["invitations"] = contact39.daily(w)
    if not 0 <= actor < len(w["people"]):
        raise ValueError
    p = w["people"][actor]
    models = manifest["assignments"][str(w["seed"])]
    labels = {r["model"]: r["label"] for r in manifest["models"]}
    stat = engine.stats(w)
    log = server.unpack(
        db.execute(
            "SELECT log FROM decisions WHERE id=? AND day=?", (world, day)
        ).fetchone()[0]
    )
    if w["cfg"].get("daily40"):
        result["dailyLife"] = daily_life(w, stat, log)
    receipts = []
    for slot in ("work", "social", "market"):
        record = log.get(f"{w['seed']}/{day}/{actor}/{slot}")
        if record:
            key = f"{w['seed']}/{day}/{actor}/{slot}/"
            calls = db.execute(
                "SELECT count(*) FROM calls WHERE k>=? AND k<?", (key, key[:-1] + "0")
            ).fetchone()[0]
            status = "系统回退" if record["status"] == "fallback" else "已结算"
            if manifest["stage"] in (
                "formal30",
                "formal30b",
                "formal30c",
                "formal31",
                *STATUS_STAGES,
            ):
                from .launch21 import count_decision

                metrics = Counter()
                count_decision(metrics, record)
                if metrics["技术未执行"]:
                    status = "有事项因格式未执行"
                elif metrics["交易方向拦截"]:
                    status = "交易方向拦截"
                elif metrics["选对象时撤回"] or metrics["复核后未执行主行动"]:
                    status = "主行动已撤回"
                elif metrics["主动放弃"]:
                    status = "主动不参与"
            receipts.append(
                {
                    "窗口": {"work": "工作", "social": "社交", "market": "晚市"}[slot],
                    "状态": status,
                    "尝试": calls,
                    "回执": record.get("receipt"),
                }
            )
    return dict(
        **result,
        world=world,
        day=day,
        actor=actor,
        people=[
            f"{q['id']:03}  {q['name']} · {labels[models[q['id']]] if q['id'] < len(models) else '新生居民'}"
            for q in w["people"]
        ],
        town={
            "在世人口": stat["population"],
            "累计死亡": w["deaths"],
            "资产基尼": stat["gini"],
            "净资产中位数": stat["netMedian"],
            "前一成占比": str(stat["top"]) + "%",
            "实际雇主": stat["activeBoss"],
            "平均幸福": stat["happy"],
            "朋友关系": stat["ties"],
            "当日技术未执行窗口": w.get("decisionAudit", {}).get("技术未执行窗口", 0),
            "当前事件": "、".join(
                f"{name}（剩{event['含今日剩余天数']}天）"
                if event["含今日剩余天数"] != "长期"
                else name
                for name, event in crisis29.active_events(w).items()
            )
            or "平常",
        },
        person={
            "状态": p.get("deathCause", "在世" if p["alive"] else "离世"),
            **(
                {
                    "欠租": p.get("rentDebt", 0),
                    "临时住处": "是" if p.get("shelter") else "否",
                    "健康负担": p.get("strain", 0),
                    "待用提效": "是" if p.get("techCredit") else "否",
                }
                if w["cfg"].get("living27")
                else {}
            ),
            "连续零餐天数": p.get("fastDays", 0),
            "连续未睡天数": p.get("awakeDays", 0),
            "累积欠餐": p.get("mealDeficit", 0),
            "实睡分钟": p.get("minutes", {}).get("睡眠", 0),
            "睡眠债分钟": p.get("debt", 0),
            "重度睡债分钟": p.get("severeDebt", 0),
            "次日效率": "离世"
            if not p["alive"] or p.get("fatal26")
            else format(p.get("capacity26", 1), ".1%"),
            "现金": p["cash"],
            "净资产": engine.net_worth(w, p),
            "幸福": p["welfare"],
            "心情": p["mood"],
            "目标": p["goal"],
            "工作": p.get("job") or "暂无",
            **(personal_day(p) if "dailyLife" in result else {}),
            "朋友": len(engine.friends(w, p)),
            "年龄": p["age"],
            "实际用餐": p.get("meals", "暂无"),
            "余餐": p.get("saved_food", 0),
        },
        receipts=receipts,
        minutes=p.get("minutes", {}),
        balance=p.get("balance", []),
        trend=[
            json.loads(row[0])["gini"]
            for row in db.execute(
                "SELECT stats FROM frames WHERE id=? AND day<=? ORDER BY day",
                (world, day),
            )
        ],
    )


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return self.send_error(403)
        url = urlsplit(self.path)
        if url.path == "/":
            mime = "text/html"
            data = Path(__file__).with_name("monitor22.html").read_bytes()
        elif url.path == "/data":
            mime = "application/json"
            try:
                args = {
                    key: int(val[0])
                    for key, val in parse_qs(url.query).items()
                    if key in ("world", "day", "actor")
                }
                with closing(sqlite3.connect(self.server.uri, uri=True)) as db:
                    db.execute("BEGIN")
                    data = json.dumps(snapshot(db, **args), ensure_ascii=False).encode()
            except (ValueError, sqlite3.Error, IndexError, TypeError):
                return self.send_error(400)
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'",
        )
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=[*STAGES, *EXTRA_STAGES])
    stage = parser.parse_args().stage
    folder = ROOT / "runs" / stage if stage in EXTRA_STAGES else location(stage)
    path = folder / "study.sqlite"
    if not path.exists():
        raise SystemExit("尚无该阶段的存档")
    port = {
        "formal29": 8774,
        "formal30": 8775,
        "formal30b": 8775,
        "formal30c": 8775,
        "formal31": 8775,
        "formal32": 8775,
        "formal33": 8775,
        "formal34": 8775,
    }.get(stage, 8773)
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as http:
        http.uri = path.as_uri() + "?mode=ro"
        print(f"http://127.0.0.1:{port}", flush=True)
        http.serve_forever()


if __name__ == "__main__":
    main()
