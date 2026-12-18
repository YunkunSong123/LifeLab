"""Supervise the frozen formal runner without changing its journal or decisions."""

import argparse
import http.client
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import closing
from datetime import datetime

from . import launch21, launch27, routes16, server

NETWORK_STOP = "ValueError: 同一模型连续传输失败，请检查服务后续跑"
TRANSIENT = {
    "URLError",
    "IncompleteRead",
    "BadStatusLine",
    "SSLEOFError",
    "SSLZeroReturnError",
    "gaierror",
    "TimeoutError",
    "ConnectionError",
    "ConnectionResetError",
    "ConnectionRefusedError",
    "ConnectionAbortedError",
    "RemoteDisconnected",
    "BrokenPipeError",
    *(f"HTTP {code}" for code in routes16.RETRY_HTTP),
}


def log(message):
    print(datetime.now().isoformat(timespec="seconds"), message, flush=True)


def retryable(folder):
    if (folder / "PAUSE").exists() or (folder / "summary.json").exists():
        return False
    tail = (folder / "progress.log").read_text("utf8").strip().splitlines()
    if not tail or tail[-1].strip() != NETWORK_STOP:
        return False
    uri = (folder / "study.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        if db.execute("SELECT 1 FROM calls WHERE reply IS NULL LIMIT 1").fetchone():
            return False
        rows = db.execute("SELECT reply FROM calls ORDER BY rowid DESC LIMIT 64")
        responses = [server.unpack(blob) for (blob,) in rows]
    errors = [r for r in responses if r.get("error")]
    return len(errors) >= 3 and all(
        not r.get("halt") and r["error"] in TRANSIENT for r in errors
    )


def online():
    # Unauthenticated HEAD only. Never submit a test inference or send credentials.
    opener = urllib.request.build_opener(routes16.NoRedirect())
    for url, _ in routes16.SERVICES.values():
        try:
            with opener.open(urllib.request.Request(url, method="HEAD"), timeout=12):
                pass
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code not in (400, 401, 403, 404, 405):
                return False
        except (OSError, http.client.HTTPException):
            return False
    return True


def wait_existing(pid):
    import _winapi

    handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, pid)
    try:
        log(f"已接管 PID {pid} 的退出监测")
        _winapi.WaitForSingleObject(handle, _winapi.INFINITE)
    finally:
        _winapi.CloseHandle(handle)


def resume(folder):
    with (folder / "progress.log").open("ab") as stream:
        process = subprocess.Popen(
            [
                sys.executable,
                "-X",
                "utf8",
                "-u",
                "-m",
                "town.launch27",
                "--start-formal",
            ],
            cwd=launch27.ROOT,
            stdin=subprocess.DEVNULL,
            stdout=stream,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        log(f"从原账本续跑 PID {process.pid}")
        return process.wait()


def supervise(folder):
    delay = 30
    while retryable(folder):
        log(f"检测到传输中断，{delay} 秒后检查两家服务")
        time.sleep(delay)
        delay = min(300, delay * 2)
        if not retryable(folder) or not online():
            continue
        if not retryable(folder):
            break
        started = time.monotonic()
        if resume(folder) == 0:
            break
        if time.monotonic() - started > 600:
            delay = 30
    log("实验完成、已暂停或非可重试故障，停止自动续跑")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--attach", type=int)
    args = parser.parse_args()
    folder = launch27.FOLDER
    with launch21.exclusive(folder / "supervisor"):
        if args.attach:
            wait_existing(args.attach)
        supervise(folder)


if __name__ == "__main__":
    main()
