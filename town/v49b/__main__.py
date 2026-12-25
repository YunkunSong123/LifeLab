"""Explicit, version-locked continuation. The default and verification modes are local."""

import argparse
import json

from .. import admit21, launch21, launch40, launch44, policy
from ..v48 import audit
from . import checks, study


def save(name, spec, result):
    study.OUTPUT.mkdir(exist_ok=True, parents=True)
    report = {"registration": policy.fingerprint(spec), **result}
    path = study.OUTPUT / name
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print(path, flush=True)


def main():
    parser = argparse.ArgumentParser(description="0.49b 邀约回应停机规则续跑")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="临时库演练第 142 日")
    mode.add_argument("--register", action="store_true", help="演练后另建登记和续跑副本")
    mode.add_argument("--start-formal", action="store_true", help="只续跑已登记的 0.49b")
    mode.add_argument("--verify", action="store_true", help="比对原库，独立重放正式第 142 日")
    mode.add_argument("--analyze", action="store_true", help="只读核对已结算日的菜单展示")
    args = parser.parse_args()
    plan = admit21.plan21()
    if args.verify or args.analyze:
        spec = study.candidate(plan)
        counts = study.verify_registration(spec)
        launch40.verify_archive(study.FOLDER / "town-source.zip", spec)
        if args.verify:
            result = checks.verify_day(study.FOLDER, spec)
            save("正式第142日核验.json", spec, {"copied": counts, "replay": result})
            print(result)
        else:
            with study.runtime(spec):
                print(audit.analyze(study.FOLDER, study.OUTPUT / study.FOLDER.name))
        return

    # Hold the parent writer lock throughout the continuation to prevent a second
    # process dispatching the same unanswered questions from the original folder.
    with launch21.exclusive(study.parent.FOLDER):
        spec = study.candidate(plan)
        print("0.49b", policy.fingerprint(spec), flush=True)
        if args.offline or args.register:
            result = checks.rehearse(plan, spec)
            print("离线整日重放通过", result["verifiedWindows"], result["verifiedCalls"])
            if args.register:
                counts = study.register(spec)
                save("续跑登记核验.json", spec, {"copied": counts, "offline": result})
                print("已登记，未发送请求", counts)
        elif args.start_formal:
            counts = study.verify_registration(spec)
            print("已逐行核对继承记录", counts, flush=True)
            with study.runtime(spec):
                launch44.dispatch(plan, spec, study.FOLDER)
        else:
            print("已登记", study.REGISTRATION.exists(), "未发送请求")


if __name__ == "__main__":
    main()
