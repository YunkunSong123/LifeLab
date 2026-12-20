"""No paid actions by default. Rehearsal, registration and start are separate explicit operations."""

import argparse
import json
from contextlib import ExitStack

from .. import admit21, launch21, launch29, launch40, launch44, policy
from ..v48c.recovery import read_only
from ..v49e import feather
from ..v49h import concurrency
from . import checks, study


def save(name, spec, report):
    study.OUTPUT.mkdir(exist_ok=True, parents=True)
    path = study.OUTPUT / name
    data = {"registration": policy.fingerprint(spec), **report}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    print(path, flush=True)


def offline(plan):
    with read_only(study.parent.FOLDER) as old:
        old.execute("BEGIN")
        spec = study.specification(plan, study.transition(old))
        return checks.rehearse(plan, spec, old)


def main():
    parser = argparse.ArgumentParser(description="0.49i 按独立居民数并行派发 Qwen")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--offline", action="store_true", help="临时库演练，不读取密钥或调用网络"
    )
    mode.add_argument("--register", action="store_true", help="验证后复制已暂停的原库")
    mode.add_argument(
        "--start-formal", action="store_true", help="从通过验证的副本续跑"
    )
    mode.add_argument("--verify", action="store_true", help="核对原库并重放切换日")
    args = parser.parse_args()
    plan = admit21.plan21()
    if args.offline:
        print("临时库演练", offline(plan))
        return
    if not (args.register or args.start_formal or args.verify):
        print("0.49i 已登记", study.REGISTRATION.is_file(), "未发送请求")
        return
    with ExitStack() as locks:
        if args.start_formal or args.register:
            for folder in study.ANCESTORS:
                locks.enter_context(launch21.exclusive(folder))
        spec = study.candidate(plan)
        print(
            "0.49i",
            policy.fingerprint(spec),
            "本轮累计上限",
            study.budget(spec),
            flush=True,
        )
        if args.register:
            with study.parent.storage():
                study.archive.verify_registration(
                    launch29.read(study.parent.REGISTRATION)
                )
            with read_only(study.parent.FOLDER) as old:
                result = checks.rehearse(plan, spec, old)
            with study.storage():
                copied = study.archive.register(spec)
            save("续跑登记核验.json", spec, {"copied": copied, "offline": result})
            return
        with study.storage():
            copied = study.archive.verify_registration(spec)
        launch40.verify_archive(study.FOLDER / "town-source.zip", spec)
        if args.verify:
            day = spec["continuation49i"]["closedDays"]["210801"] + 1
            result = [checks.verify_day(study.FOLDER, spec, d) for d in (day - 1, day)]
            save("切换日核验.json", spec, {"copied": copied, "replay": result})
            return
        feather.catalog()
        feather.account(feather.key())
        print("并发容量核对", concurrency.check_capacity(spec), flush=True)
        with study.runtime(spec), feather.endpoint():
            launch44.dispatch(dict(plan, models=spec["models"]), spec, study.FOLDER)


if __name__ == "__main__":
    main()
