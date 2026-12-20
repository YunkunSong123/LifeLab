"""Offline checks only. Never open a paid session or modify a formal world."""

import argparse
import json

from . import history, offline, stress, tables


def save(name, data):
    path = offline.OUTPUT / name
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stress", action="store_true", help="重算六对独立的三年规则世界")
    parser.add_argument("--tables", action="store_true", help="用已完成的三年结果生成对照表")
    args = parser.parse_args()
    offline.OUTPUT.mkdir(exist_ok=True, parents=True)
    check = offline.verify()
    save("offline.json", check)
    print("模拟回执", check["simulation"]["simulatedReceipts"], "职业选项", check["previews"])
    if args.stress:
        results = stress.paired()
        save("paired.json", results)
    if args.tables or args.stress:
        results = json.loads((offline.OUTPUT / "paired.json").read_text("utf-8"))
        tables.export(offline.OUTPUT, results)
        save("positions.json", history.positions())
        print("对照文件", offline.OUTPUT)


if __name__ == "__main__":
    main()
