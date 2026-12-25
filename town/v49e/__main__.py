"""No paid actions by default. Probe, register and start are separate explicit operations."""

import argparse
import json
from contextlib import ExitStack

from .. import admit21, launch21, launch29, launch40, launch44, policy
from ..v48c.recovery import read_only
from . import checks, feather, probe, study


def save(name, spec, report):
    study.OUTPUT.mkdir(exist_ok=True, parents=True)
    path = study.OUTPUT / name
    data = {"registration": policy.fingerprint(spec), **report}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    print(path, flush=True)


def offline(plan):
    with read_only(study.parent.FOLDER) as old:
        old.execute("BEGIN")
        spec = study.specification(
            plan, study.transition(old), {"offline": True, "feeCNY": 0.0}
        )
        return checks.rehearse(plan, spec, old)


def main():
    parser = argparse.ArgumentParser(
        description="0.49e 独立验证 Featherless 并按决策窗口切换"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--offline", action="store_true", help="临时库演练，不读取密钥或调用网络"
    )
    mode.add_argument(
        "--account", action="store_true", help="只查模型及账户，不发送推理"
    )
    mode.add_argument(
        "--probe", action="store_true", help="仅发送合成验证题，总预算 0.05 元"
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
    if args.account:
        print(feather.catalog())
        print("按量账户已确认，余额（美元）", feather.account(feather.key()))
        return
    if args.probe:
        print("独立渠道验证", probe.run())
        return
    if not (args.register or args.start_formal or args.verify):
        print("0.49e 已登记", study.REGISTRATION.is_file(), "未发送请求")
        return
    with ExitStack() as locks:
        if args.start_formal or args.register:
            for folder in study.ANCESTORS:
                locks.enter_context(launch21.exclusive(folder))
        spec = study.candidate(plan)
        print(
            "0.49e",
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
            day = spec["continuation49e"]["closedDays"]["210801"] + 1
            result = [checks.verify_day(study.FOLDER, spec, d) for d in (day - 1, day)]
            save("切换日核验.json", spec, {"copied": copied, "replay": result})
            return
        feather.catalog()
        feather.account(feather.key())
        with study.runtime(spec), feather.endpoint():
            launch44.dispatch(dict(plan, models=spec["models"]), spec, study.FOLDER)


if __name__ == "__main__":
    main()
