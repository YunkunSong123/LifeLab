"""Re-run every pilot decision against the original receipts with network disabled."""

from concurrent.futures import ThreadPoolExecutor
import json
from . import engine, admit21, batch21, launch21, meter21, server
from .policy import fingerprint


def verify(stage):
    folder = launch21.location(stage)
    plan = admit21.plan21()
    spec = launch21.specification(stage, plan)
    if not (folder / "study.sqlite").exists():
        raise ValueError("缺少存档")
    with launch21.exclusive(folder):
        journal = meter21.Journal(folder / "study.sqlite", spec)
        try:

            def blocked(*args):
                raise ValueError("禁止外部请求")

            # Use read-only SQL during replay. Even a missing key cannot be reserved.
            journal.db.execute("PRAGMA query_only=ON")
            meter = meter21.Meter(journal, plan, 5, blocked, True)
            seed = launch21.STAGES[stage][0][0]
            w = engine.create(100, seed)
            total = 0
            with ThreadPoolExecutor(max_workers=6) as pool:
                for day in range(1, 8):
                    session = batch21.Session(100, seed, plan, pool, meter)
                    engine.advance(w, decisions=session)
                    w["history"].clear()
                    row = journal.db.execute(
                        "SELECT f.model,d.log FROM frames f JOIN decisions d USING(id,day) WHERE id=1 AND day=?",
                        (day,),
                    ).fetchone()
                    if (
                        not row
                        or fingerprint(server.unpack(row[0])) != fingerprint(w)
                        or fingerprint(server.unpack(row[1]))
                        != fingerprint(session.log)
                    ):
                        raise ValueError(f"第{day}日回放不一致")
                    total += len(session.log)
            info = launch21.summarize(journal, stage, plan)
            evidence = dict(
                阶段=stage,
                天数=w["day"],
                窗口=total,
                终态=fingerprint(w),
                统计=fingerprint(info),
                协议=fingerprint(spec),
            )
            (folder / "verified.json").write_text(
                json.dumps(evidence, ensure_ascii=False, indent=2), "utf8"
            )
            return evidence
        finally:
            journal.db.close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["offline", "pilot"])
    print(verify(parser.parse_args().stage))
