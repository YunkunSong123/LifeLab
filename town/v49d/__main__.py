"""Read-only by default. Paid execution requires a verified, separate continuation."""

import argparse
import json
from contextlib import ExitStack

from .. import admit21, launch21, launch29, launch40, launch44, policy
from ..v48 import audit
from . import checks, study


def save(name, spec, result):
    study.OUTPUT.mkdir(exist_ok=True, parents=True)
    report = {"registration": policy.fingerprint(spec), **result}
    path = study.OUTPUT / name
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print(path, flush=True)


def main():
    parser = argparse.ArgumentParser(description="0.49d Qwen 自适应调速，沿用原有决策和预算")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="临时库演练连续限流和第 324 天重放")
    mode.add_argument("--register", action="store_true", help="演练后复制并登记，禁止覆盖已有目录")
    mode.add_argument("--start-formal", action="store_true", help="从独立续跑库接着运行")
    mode.add_argument("--verify", action="store_true", help="核对原库并重放第 323、324 天")
    mode.add_argument("--analyze", action="store_true", help="核对菜单和位置")
    args = parser.parse_args()
    plan = admit21.plan21()
    with ExitStack() as locks:
        if args.start_formal or args.register:
            for folder in study.ANCESTORS:
                locks.enter_context(launch21.exclusive(folder))
        spec = study.candidate(plan)
        print("0.49d", policy.fingerprint(spec), flush=True)
        if args.register or args.offline:
            result = checks.rehearse(plan, spec)
            print("临时库重放通过", result["windows"], result["calls"], result["networkRetries"])
            if args.register:
                with study.parent.storage():
                    study.archive.verify_registration(launch29.read(study.parent.REGISTRATION))
                with study.storage():
                    counts = study.archive.register(spec)
                save("续跑登记核验.json", spec, {"copied": counts, "offline": result})
                print("已登记，未发送请求", counts)
            return
        if not (args.verify or args.start_formal or args.analyze):
            print("已登记", study.REGISTRATION.exists(), "未发送请求")
            return
        with study.storage():
            counts = study.archive.verify_registration(spec)
        launch40.verify_archive(study.FOLDER / "town-source.zip", spec)
        print("已逐行核对继承记录", counts, flush=True)
        if args.verify:
            replay = [checks.verify_day(study.FOLDER, spec, d) for d in (323, 324)]
            save("第323至324天核验.json", spec, {"copied": counts, "replay": replay})
            print(replay)
        else:
            with study.runtime(spec):
                if args.analyze:
                    print(audit.analyze(study.FOLDER, study.OUTPUT / study.FOLDER.name))
                elif args.start_formal:
                    launch44.dispatch(plan, spec, study.FOLDER)


if __name__ == "__main__":
    main()
