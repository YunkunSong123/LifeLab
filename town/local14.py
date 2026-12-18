"""Small real local inference pilot. A local model never inherits a cloud route label."""

import argparse
import json
import time
import urllib.request
from collections import Counter

from . import engine
from .community import CommunitySession
from .food14 import OUT
from .policy import fingerprint

ADDRESS = "http://127.0.0.1:11434"
MODEL = "qwen2.5:0.5b"
SIZE = 10
SEED = 140301
DAYS = 3


def schema(data):
    fields = {
        "pick": {"type": "string", "enum": list(data["选项"])},
        "message": {"type": "string", "maxLength": 120},
    }
    for k, values in data["附加选项"].items():
        if isinstance(values, list):
            fields[k] = {"type": "string", "enum": values}
        elif k == "satisfaction":
            fields[k] = {"type": "integer", "minimum": 0, "maximum": 10}
        elif k == "profile":
            fields[k] = {
                "type": "array",
                "items": {"type": "integer", "minimum": 1, "maximum": 5},
                "minItems": 9,
                "maxItems": 9,
            }
        elif k == "reflection":
            fields[k] = {"type": "string", "maxLength": 160}
    return {
        "type": "object",
        "properties": fields,
        "required": ["pick"],
        "additionalProperties": False,
    }


def conditional_schema(data):
    """Group picks with identical legal fields; validation still checks every answer."""
    base = schema(data)["properties"]
    groups = {}
    for action in data["选项"]:
        permitted = set(base)
        if not action.startswith(
            ("meet", "friend", "home", "date", "child", "give", "refer")
        ):
            permitted.remove("message")
        if action == "pass":
            permitted.difference_update(("extra", "outing", "pool"))
        groups.setdefault(frozenset(permitted), []).append(action)
    variants = []
    for keys, picks in groups.items():
        fields = {k: v for k, v in base.items() if k in keys}
        fields["pick"] = {"type": "string", "enum": picks}
        variants.append(
            dict(
                type="object",
                properties=fields,
                required=["pick"],
                additionalProperties=False,
            )
        )
    return variants[0] if len(variants) == 1 else {"oneOf": variants}


class Local:
    def __init__(self, conditional=True):
        self.format = conditional_schema if conditional else schema
        self.calls = []
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with self.http.open(ADDRESS + "/api/tags", timeout=5) as response:
            models = json.load(response)["models"]
        self.digest = next(m["digest"] for m in models if m["name"] == MODEL)

    def __call__(self, route, messages):
        if route != "local/" + MODEL:
            raise ValueError("local route mismatch")
        observation = json.loads(messages[1]["content"])
        payload = dict(
            model=MODEL,
            messages=messages,
            stream=False,
            format=self.format(observation),
            options=dict(
                num_ctx=2048,
                num_predict=120,
                temperature=0.4,
                seed=SEED + len(self.calls),
                num_thread=3,
            ),
            keep_alive="2m",
        )
        request = urllib.request.Request(
            ADDRESS + "/api/chat",
            data=json.dumps(payload, ensure_ascii=False).encode(),
            headers={"Content-Type": "application/json"},
        )
        start = time.monotonic()
        with self.http.open(request, timeout=120) as response:
            answer = json.load(response)
        self.calls.append(
            dict(
                seconds=round(time.monotonic() - start, 3),
                input=answer.get("prompt_eval_count", 0),
                output=answer.get("eval_count", 0),
                finish=answer.get("done_reason", ""),
            )
        )
        if len(self.calls) % 10 == 0:
            print("local attempts", len(self.calls), self.calls[-1], flush=True)
        return answer["message"]["content"]


def session_for(**kwargs):
    session = CommunitySession(SIZE, SEED, **kwargs)
    session.routes = ["local/" + MODEL] * SIZE
    return session


def summarize(session):
    totals = Counter()
    slots = {}
    for key, entry in session.log.items():
        slot = key.split("/")[-1]
        counts = slots.setdefault(slot, Counter())
        pick = entry["result"][0]
        menu = list(json.loads(entry["messages"][1]["content"])["选项"])
        for c in (totals, counts):
            c["decisions"] += 1
            c["attempts"] += len(entry["attempts"])
            c[entry["status"]] += 1
            if entry["status"] == "valid":
                c["firstTry"] += int(len(entry["attempts"]) == 1)
                c["pass"] += int(pick == "pass")
                c["firstListed"] += int(pick == menu[0])
                c["nonPass"] += int(pick != "pass")
    return dict(totals=totals, slots=slots)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", action="store_true", help="复现旧的宽松字段格式")
    parser.add_argument(
        "--conditional", action="store_true", help="使用新版分动作格式（默认）"
    )
    args = parser.parse_args()
    if args.baseline and args.conditional:
        parser.error("只能选择一种格式")
    name = "local" if args.baseline else "conditional"
    partial = OUT / (name + "-partial.jsonl")
    transcript = OUT / (name + ".jsonl")
    if transcript.exists():
        raise SystemExit("保留已完成的记录。请在空结果目录另跑。")
    local = Local(conditional=not args.baseline)
    s = session_for(transport=local)
    w = engine.create(SIZE, SEED)
    days = []
    for day in range(1, DAYS + 1):
        engine.advance(w, decisions=s)
        days.append(
            dict(
                day=day,
                hash=fingerprint(w),
                food=w["foodAudit"]["made"],
                sales=w["market"]["sold"],
                zero=sum(not p["meals"] for p in w["people"]),
                work=sum(p["hours"] > 0 for p in w["people"]),
                meetings=sum(r["kind"] == "meeting" for r in w["evidence"]),
            )
        )
        print(days[-1], flush=True)
        s.write(partial)
    partial.rename(transcript)
    replay = session_for(replay=transcript)
    other = engine.create(SIZE, SEED)
    for r in days:
        engine.advance(other, decisions=replay)
        assert fingerprint(other) == r["hash"]
    assert replay.used == set(s.log)
    result = dict(
        model=MODEL,
        digest=local.digest,
        seed=SEED,
        n=SIZE,
        days=days,
        replayed=len(replay.used),
        reports=sum(bool(p.get("reports")) for p in w["people"]),
        profiles=sum(bool(p.get("profiles")) for p in w["people"]),
        **summarize(s),
        calls=local.calls,
    )
    (OUT / (name + ".json")).write_text(
        json.dumps(result, indent=2, ensure_ascii=False), "utf8"
    )
    print(result["totals"])


if __name__ == "__main__":
    main()
