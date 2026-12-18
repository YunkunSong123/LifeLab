"""Cross all five models with paired versions of the same historical target prompt."""

import argparse
import json
import random
import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from pathlib import Path

from . import (
    admit21,
    choice31,
    label32,
    launch21,
    launch28,
    launch29,
    launch30,
    meter21,
    neutral32,
    plain31,
    policy,
    roles34,
    routes16,
    server,
    social30,
)

FOLDER = launch21.ROOT / "runs/cue37"
CAP = 4


def sample():
    """Select by past mail and current action only, before reading any target answer."""
    folder = launch21.ROOT / "runs/formal30c"
    groups = {}
    with closing(
        sqlite3.connect((folder / "study.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        for day, blob in db.execute(
            "SELECT day,log FROM decisions WHERE id=1 AND day>1 ORDER BY day"
        ):
            for key, row in server.unpack(blob).items():
                if not key.endswith("/social"):
                    continue
                valid = [
                    s
                    for s in row["phases31"]
                    if s["phase"] == "action" and "error" not in s
                ]
                if not valid:
                    continue
                menu = plain31.prepare(choice31.build(row["messages"], row["mapping"]))
                action, _ = choice31.action_result(
                    menu,
                    label32.normalize(menu, valid[0]["raw"], effects=neutral32.EFFECTS),
                )
                if action not in social30.DIRECT:
                    continue
                obs = menu["obs"]
                previous = [
                    [peer, text]
                    for d, peer, title, text in obs["本人最近发出"]
                    if title
                    == roles34._title(social30.DIRECT[action], d, obs["本人"], peer)
                    and text.strip()
                    and not text.endswith("…（摘要）")
                ]
                if not previous:
                    continue
                visible = neutral32.target_prompt(menu, action)
                first = next(s for s in row["phases31"] if s["phase"] == "target")
                if policy.fingerprint(visible) != first["prompt"]:
                    raise ValueError("历史目标提示重建不符")
                masked = deepcopy(menu)
                for sent in masked["obs"]["本人最近发出"]:
                    sent[3] = ""
                hidden = neutral32.target_prompt(masked, action)
                if any(text in hidden[1]["content"] for _, text in previous):
                    continue
                actor = key.split("/")[2]
                case = {
                    "key": key,
                    "action": action,
                    "previous": previous,
                    "visible": visible,
                    "hidden": hidden,
                    "targets": list(menu["groups"][action]),
                }
                groups.setdefault(actor, []).append(case)
    return [
        min(cases, key=lambda c: policy.fingerprint(["cue37", c["key"]]))
        for cases in groups.values()
    ]


def score(case, raw):
    try:
        obj = choice31.parse(raw)
    except ValueError:
        return "invalid"
    if obj == {"cancel": True}:
        return "cancel"
    target, text = obj.get("to"), obj.get("message", "")
    if target not in case["targets"] or not isinstance(text, str):
        return "invalid"
    if not text.strip():
        return "empty"
    if [target, text] in case["previous"]:
        return "repeat"
    if any(text == past for _, past in case["previous"]):
        return "otherPeer"
    return "different"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    plan["models"] = [
        dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]
    ]
    path = FOLDER / "cases.json"
    cases = launch29.read(path) if path.exists() else sample()
    tasks = [
        (i, model["model"], kind)
        for i in range(len(cases))
        for model in plan["models"]
        for kind in ("visible", "hidden")
    ]
    random.Random("cue37/paired").shuffle(tasks)
    spec = {
        "stage": "cue37",
        "cases": policy.fingerprint(cases),
        "cap": CAP,
        "n": len(tasks),
        "plan": policy.fingerprint(plan),
        "order": policy.fingerprint(tasks),
        "code": policy.fingerprint(Path(__file__).read_text("utf8")),
    }
    print(len(cases), len(tasks), Counter(c["action"] for c in cases), flush=True)
    if not args.live:
        return
    if (
        launch30.FOLDER.exists()
        or not admit21.report()["通过"]
        or sum(launch29.retired37()["previousSpend"].values()) + CAP + 4
        > launch30.TOTAL
    ):
        raise ValueError("余额或阶段不符合单因素比较条件")
    with launch21.exclusive(FOLDER):
        if not path.exists():
            path.write_text(policy.encode(cases), "utf8")
        manifest = FOLDER / "manifest.json"
        if manifest.exists() and launch29.read(manifest) != spec:
            raise ValueError("试题或执行顺序变化")
        if not manifest.exists():
            manifest.write_text(policy.encode(spec), "utf8")
        keys = routes16.credentials({r["service"] for r in plan["models"]})

        def send(route, body):
            return routes16.submit(route, body, keys[route["service"]])

        journal = meter21.Journal(FOLDER / "study.sqlite", spec)
        with closing(journal.db), ThreadPoolExecutor(12) as pool:
            meter = launch28.ReliableMeter(journal, plan, CAP, send)

            def ask(task):
                i, model, kind = task
                case = cases[i]
                raw = meter(f"cue37/{i}/{model}/social/{kind}/1", model, case[kind])
                return score(case, raw)

            rows = {
                task: status
                for task, status in zip(tasks, pool.map(ask, tasks), strict=True)
            }
            scores = {}
            for route in plan["models"]:
                model = route["model"]
                pairs = [
                    (rows[i, model, "visible"], rows[i, model, "hidden"])
                    for i in range(len(cases))
                ]
                scores[model] = {
                    "visible": Counter(a for a, b in pairs),
                    "hidden": Counter(b for a, b in pairs),
                    "visibleOnly": sum(
                        a == "repeat" and b != "repeat" for a, b in pairs
                    ),
                    "hiddenOnly": sum(
                        a != "repeat" and b == "repeat" for a, b in pairs
                    ),
                }
            result = {
                "manifest": policy.fingerprint(spec),
                "n": len(cases),
                "scores": scores,
                "cost": round(meter.spent, 10),
                "rows": [[*k, v] for k, v in rows.items()],
            }
            (FOLDER / "summary.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2), "utf8"
            )
            print(scores, meter.spent)


if __name__ == "__main__":
    main()
