"""Paid only with --live. Frozen, paired questions without world writes or actions."""

import argparse
import hashlib
import json
import random
import sqlite3
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path

from .. import (
    admit21, cognition17, launch21, launch28, launch29, launch40, launch44,
    meter21, policy, replay35, routes16, server,
)
from . import choice

FOLDER = launch44.ROOT / "runs" / "position45"
OUTPUT = launch44.ROOT / "output" / "position45"
CONTROL = "8ab5a534b41ab8fec83a6b71cd3fde9b418e1772bd1bfb7576482b0f72d85a99"
DATABASE = "5056e2e003237fafbf6467d3aab781799c5900ec772e4b553f29c243870ff137"
LLAMA = "meta-llama/llama-3.1-8b-instruct"
SEED = 450120


@dataclass
class Task:
    key: str
    model: str
    messages: list
    view: cognition17.Presentation
    form: choice.Question
    menu: dict | None = None

    def result(self, raw):
        variant = self.key.split("/")[-1]
        obs = json.loads(self.view.messages[1]["content"])
        record = dict(key=self.key, model=self.model, valid=False)
        if self.menu:
            record["first"] = next(iter(self.menu.values()))
            try:
                selected = choice.service_reply(raw, self.menu)
            except ValueError:
                return record
            return dict(record, valid=True, pick=selected)
        meal = obs.get("今晚用餐")
        if meal:
            record["hungry"] = not (meal["今天已吃"] or meal["家中可吃餐数"])
        record["first"] = self.view.mapping[obs["选项"][0]["编号"]]
        market = "/market/" in self.key and variant.startswith("new")
        decoded = choice.primary_reply(raw, self.form, market)
        try:
            draft = launch28.normalize(
                self.view, decoded, self.view.mapping.values(),
                obs["可选顶层字段及合法值"], typed_codes=True,
            )
        except ValueError:
            return record
        answer = json.loads(self.view.decode(draft))
        return dict(record, valid=True, pick=answer["pick"], leisure=answer.get("leisure"))


def rearrange(row, first, swap_codes=False):
    messages = deepcopy(row["messages"])
    mapping = row["mapping"].copy()
    obs = json.loads(messages[1]["content"])
    items = obs["选项"]
    pair = {mapping[item["编号"]]: item for item in items}
    other = "1" if first == "0" else "0"
    head = [pair[first], pair[other]]
    obs["选项"] = head + [item for item in items if mapping[item["编号"]] not in ("0", "1")]
    if swap_codes:
        a, b = head
        ca, cb = a["编号"], b["编号"]
        a["编号"], b["编号"] = cb, ca
        mapping[ca], mapping[cb] = mapping[cb], mapping[ca]
    choice.encode_observation(messages, obs)
    return cognition17.Presentation(messages, mapping, row["budget"])


def tasks():
    blocks = defaultdict(list)
    work = []
    uri = (launch44.TRIAL / "study.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        for day, blob in db.execute("SELECT day, log FROM decisions WHERE id=1 AND day>0 ORDER BY day"):
            for k, row in sorted(server.unpack(blob).items()):
                if k.endswith("/market") and day == 3:
                    blocks[row["route"]].append(row)
                elif k.endswith("/work") and (day == 1 or row["route"] == LLAMA):
                    work.append(row)
                else:
                    continue
                original = choice.question(k, row["messages"], split=False)
                if policy.fingerprint(original.messages) != row["menu41"]["wire"][0]["messagesHash"]:
                    raise ValueError("不能重建原题 " + k)
    if len(blocks) != 5 or any(len(rows) != 20 for rows in blocks.values()) or len(work) != 140:
        raise ValueError("冻结样本不符")
    rng = random.Random(SEED)
    questions = []
    for model, rows in sorted(blocks.items()):
        rng.shuffle(rows)
        for index, row in enumerate(rows):
            k = row["key"]
            anchor = str(index % 2)
            variants = [
                ("old0", "0"), ("old1", "1"), ("new0", "0"), ("new1", "1"),
                ("newRepeat", anchor), ("newCodes", anchor),
            ]
            for name, first in variants:
                view = rearrange(row, first, swap_codes=name == "newCodes")
                form = choice.question(k, view.messages, split=name.startswith("new"))
                questions.append(Task(k + "/" + name, model, form.messages, view, form))
            # This hypothetical draft only tests the separate service question.
            # No model response is replaced, and nothing is sent to a world.
            view = cognition17.Presentation(row["messages"], row["mapping"], row["budget"])
            form = choice.question(k, view.messages)
            single = next(code for code, amount in view.mapping.items() if amount == "1")
            draft = policy.encode({"pick": single})
            menu = choice.service_menu(k, view, form, draft)
            if menu:
                prompt = choice.service_prompt(view, draft, menu)
                questions.append(Task(k + "/service", model, prompt, view, form, menu))
    for row in work:
        k = row["key"]
        view = cognition17.Presentation(row["messages"], row["mapping"], row["budget"])
        for name in ("old", "new"):
            form = choice.question(k, view.messages, split=name == "new")
            questions.append(Task(k + "/" + name, row["route"], form.messages, view, form))
    rng.shuffle(questions)
    if len(questions) != 978 or len({task.key for task in questions}) != len(questions):
        raise ValueError("测试数目或键值不符")
    return questions


def prepare(plan):
    previous = launch44.trial_spec(launch44.candidate(plan))
    proof = launch29.read(launch44.TRIAL / "verified.json")
    if (policy.fingerprint(previous) != CONTROL or proof["manifest"] != CONTROL
            or not proof["ok"] or proof["database"] != DATABASE
            or launch40.database_hash(launch44.TRIAL) != DATABASE):
        raise ValueError("对照版本或证据不一致")
    calls, fee = launch40.ledger(launch44.TRIAL, previous, {1: 3})
    if (calls, fee) != (proof["calls"], proof["cost"]):
        raise ValueError("对照账本不符")
    questions = tasks()
    sources = {
        name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
        for name in ("__init__.py", "choice.py", "probe.py")
    }
    spec = {
        "stage": FOLDER.name, "seed": previous["seed"], "end": previous["end"],
        "control": CONTROL, "database": DATABASE, "revision45": sources,
        "previousSpend": {**previous["previousSpend"], launch44.TRIAL.name: fee},
        "combinedLimit": previous["combinedLimit"], "cap": round(previous["cap"] - fee, 10),
        "models": plan["models"], "shuffle": SEED, "count": len(questions),
        "questions": policy.fingerprint([(q.key, q.model, q.messages) for q in questions]),
        "outcomes": ["work.firstValid", "market.pick>0", "service.firstValid"],
        "design": "day3 all 100, swap 0/1 order, repeat and recode one balanced arm; "
                  "service after hypothetical 1; work day1 all plus Llama days 2 and 3",
    }
    launch40.budget(spec)
    return spec, questions


def archive(spec):
    manifest = FOLDER / "manifest.json"
    if not manifest.exists():
        with manifest.open("x", encoding="utf8") as file:
            json.dump(spec, file, ensure_ascii=False, indent=2)
    if launch29.read(manifest) != spec:
        raise ValueError("已登记条件不同，拒绝接写")
    path = FOLDER / "source.zip"
    if not path.exists():
        with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as files:
            for name in spec["revision45"]:
                files.write(Path(__file__).with_name(name), "town/v45/" + name)
            files.write(manifest, "manifest.json")
    with zipfile.ZipFile(path) as files:
        if json.loads(files.read("manifest.json")) != spec:
            raise ValueError("源码存档清单不一致")
        for name, digest in spec["revision45"].items():
            if hashlib.sha256(files.read("town/v45/" + name)).hexdigest() != digest:
                raise ValueError("存档源码不符")


def dispatch(plan, spec, questions):
    if (FOLDER / "PAUSE").exists() or (FOLDER / "verified.json").exists():
        raise ValueError("已完成或暂停，不能重新请求")
    keys = routes16.credentials({r["service"] for r in plan["models"]})

    def submit(route, body):
        return routes16.submit(route, body, keys[route["service"]])

    journal = meter21.Journal(FOLDER / "study.sqlite", spec)
    with closing(journal.db):
        meter = launch28.ReliableMeter(journal, plan, launch40.budget(spec), submit)

        def send(task):
            if (FOLDER / "PAUSE").exists():
                meter.fail("已暂停")
            meter(task.key, task.model, task.messages)

        with ThreadPoolExecutor(max_workers=10) as pool:
            pending = [pool.submit(send, task) for task in questions]
            try:
                for count, future in enumerate(as_completed(pending), 1):
                    future.result()
                    if count % 100 == 0:
                        print(count, "估计含预留", round(meter.spent, 5), flush=True)
            except BaseException:
                meter.stop.set()
                for future in pending:
                    future.cancel()
                raise


def verify(plan, spec, questions):
    uri = (FOLDER / "study.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        if json.loads(db.execute("SELECT spec FROM meta").fetchone()[0]) != spec:
            raise ValueError("诊断题目或版本变化")
        if any(db.execute("SELECT 1 FROM " + table + " LIMIT 1").fetchone()
               for table in ("worlds", "frames", "decisions")):
            raise ValueError("诊断库不应含世界或结算")
        receipts = replay35.Receipts(db, plan, spec, spec["end"])
        results = [q.result(receipts(q.key, q.model, q.messages)) for q in questions]
        if (receipts.used != set(receipts.calls) or receipts.pending
                or not 0 <= receipts.fee <= spec["cap"]):
            raise ValueError("费用或回执数量异常")
        calls = [server.unpack(row[0]) for row in db.execute("SELECT reply FROM calls")]
    fee = round(receipts.fee, 10)
    remaining = round(spec["combinedLimit"] - sum(spec["previousSpend"].values()) - fee, 10)
    proof = dict(
        manifest=policy.fingerprint(spec), database=launch40.database_hash(FOLDER),
        count=len(results), calls=len(calls), retries=receipts.retries,
        cost=fee, remaining=remaining, results=policy.fingerprint(results),
        zeroReasoning=sum(call.get("reasoning_tokens") == 0 for call in calls),
        noReasoningCount=sum(not call.get("error") and call.get("reasoning_tokens") is None
                             for call in calls),
        truncated=sum(call.get("finish") == "length" for call in calls),
    )
    path = FOLDER / "verified.json"
    if not path.exists():
        with path.open("x", encoding="utf8") as file:
            json.dump(proof, file, indent=2)
    if launch29.read(path) != proof:
        raise ValueError("复核结果有变化")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), "utf8")
    print(json.dumps(proof, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    plan = admit21.plan21()
    spec, questions = prepare(plan)
    print("诊断题数", len(questions), "上限", spec["cap"], flush=True)
    if not (args.live or args.verify):
        return
    if args.verify and not (FOLDER / "study.sqlite").exists():
        raise ValueError("无诊断库")
    plan["models"] = [dict(r, input_reserve=routes16.SOCIAL_INPUT) for r in plan["models"]]
    with launch21.exclusive(FOLDER):
        archive(spec)
        if args.live:
            dispatch(plan, spec, questions)
        verify(plan, spec, questions)


if __name__ == "__main__":
    main()
