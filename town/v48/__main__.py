"""Use python -m town.v48 --offline for a provider-free interrupted rehearsal."""

import argparse
import json
from pathlib import Path

from .. import admit21, launch21, launch29, launch40, launch44, policy
from . import audit, study


def main():
    parser = argparse.ArgumentParser(description="0.48 菜单位置均衡与校正，默认只检查候选版本")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--analyze", type=Path, metavar="FOLDER", help="只读已结算日")
    mode.add_argument("--offline", action="store_true", help="双种子离线中断与回放")
    mode.add_argument("--validate-live", action="store_true", help="付费三日短试")
    mode.add_argument("--verify", action="store_true", help="只复核新版短试")
    mode.add_argument("--register", action="store_true", help="核对短试并登记新世界")
    mode.add_argument("--start-formal", action="store_true", help="启动已登记的付费新世界")
    args = parser.parse_args()
    if args.analyze:
        result = audit.analyze(args.analyze, study.OUTPUT / args.analyze.resolve().name)
        print(json.dumps(result, ensure_ascii=False))
        return
    plan = admit21.plan21()
    spec = study.candidate(plan)
    if args.offline:
        results = {}
        for seed in launch21.STAGES["formal"][0]:
            results[str(seed)] = study.check_offline(plan, spec, seed)
            print(seed, results[str(seed)]["audit"], flush=True)
        save(study.OUTPUT / "offline" / "验证.json", results, mode="w")
        return
    with study.runtime():
        if (args.validate_live or args.register) and (
            study.REGISTRATION.exists() or study.FOLDER.exists()
        ):
            raise ValueError("已有正式登记或正式目录")
        if args.validate_live:
            launch44.dispatch(plan, launch44.trial_spec(spec), study.TRIAL)
        if args.validate_live or args.verify:
            with launch21.exclusive(study.TRIAL):
                proof = study.verify_trial(launch44.trial_spec(spec))
                path = study.TRIAL / "verified.json"
                if path.exists():
                    if launch29.read(path) != proof:
                        raise ValueError("已有核验记录与重放不符")
                else:
                    save(path, proof)
            print("已核验", proof["calls"], proof["cost"])
        elif args.register:
            registered = study.registration(spec)
            save(study.REGISTRATION, registered)
            print("已登记", policy.fingerprint(registered))
        elif args.start_formal:
            frozen = launch29.read(study.REGISTRATION)
            if frozen != study.registration(spec):
                raise ValueError("登记、源码或前次对照已变化")
            launch44.dispatch(plan, frozen, study.FOLDER)
            audit.analyze(study.FOLDER, study.OUTPUT / study.FOLDER.name)
        else:
            print("候选 0.48", policy.fingerprint(spec), "短试前预算余", launch40.budget(spec))
            print("已登记", study.REGISTRATION.exists(), "未发起请求")


def save(path, value, mode="x"):
    with path.open(mode, encoding="utf8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
