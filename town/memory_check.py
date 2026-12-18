"""Continue the offline pilot through two full periods. Count matched inputs."""

import json
from statistics import mean

from . import engine
from .community import CommunitySession
from .community_pilot import CommunityFixture
from .meter import estimate
from .policy import encode, fingerprint
from .schedule_trial import CONDITIONS, OUT


def main():
    import tiktoken

    pilot = json.loads((OUT / "pilot.json").read_text("utf8"))
    seed = pilot["seed"]
    session = CommunitySession(100, seed, transport=CommunityFixture())
    world = engine.legacy(100, seed, CONDITIONS["combined"])
    for day in range(1, 64):
        engine.advance(world, decisions=session)
        if day <= 35 and fingerprint(world) != pilot["hashes"][day - 1]:
            raise ValueError("35-day trajectory changed")
    tokenizer = tiktoken.get_encoding("o200k_base")
    report = {}
    for start in (29, 57):
        full, stripped = [], []
        for key, row in session.log.items():
            day = int(key.split("/")[1])
            if not start <= day < start + 7:
                continue
            system, user = row["messages"]
            data = json.loads(user["content"])
            periods = data.pop("个人分期合计")
            assert len(periods) == (start - 1) // 28
            system_size = len(tokenizer.encode_ordinary(system["content"]))
            for target, text in ((full, user["content"]), (stripped, encode(data))):
                target.append(
                    dict(
                        route=row["route"],
                        tokens=system_size + len(tokenizer.encode_ordinary(text)),
                    )
                )
        report[str(start)] = dict(
            full=estimate(full),
            stripped=estimate(stripped),
            difference=round(
                mean(
                    a["tokens"] - b["tokens"]
                    for a, b in zip(full, stripped, strict=True)
                ),
                2,
            ),
        )
        print(
            start,
            len(full),
            report[str(start)]["difference"],
            report[str(start)]["full"],
        )
    (OUT / "memory.json").write_text(json.dumps(report, indent=2), "utf8")


if __name__ == "__main__":
    main()
