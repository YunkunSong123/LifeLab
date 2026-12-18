"""Reconcile holdout ledgers, then summarize the four matched comparisons."""

import hashlib
import json
from statistics import correlation, mean
from zipfile import ZipFile

from .diagnose import save
from .holdout import ARMS, OUT, SEEDS
from .mobility import ranks
from .report import ROOT, records


def ratio(a, b, scale=1):
    return round(scale * a / b, 6) if b else ""


def lower_tail(values):
    cutoff = sorted(values)[19]
    return {i for i, v in enumerate(values) if v <= cutoff}


def mobility(founders, previous):
    net = [float(p["net"]) for p in founders]
    bottom = lower_tail(net)
    stressed = {i for i, p in enumerate(founders) if int(p["zero"]) >= 30}
    result = dict(
        bottom=len(bottom),
        over30=len(stressed),
        bottomOver30=len(bottom & stressed),
        rho="",
        prevBottom="",
        retained="",
        retainedPct="",
        repeated30="",
        oldOver30="",
    )
    if previous:
        old = [float(p["net"]) for p in previous]
        prior = lower_tail(old)
        old_stress = {i for i, p in enumerate(previous) if int(p["zero"]) >= 30}
        kept = len(prior & bottom)
        if min(len(set(old)), len(set(net))) > 1:
            result["rho"] = round(correlation(ranks(old), ranks(net)), 5)
        result.update(
            prevBottomZeroPct=ratio(
                sum(int(founders[i]["zero"]) for i in prior), len(prior) * 360, 100
            ),
            otherZeroPct=ratio(
                sum(int(p["zero"]) for i, p in enumerate(founders) if i not in prior),
                (len(founders) - len(prior)) * 360,
                100,
            ),
            prevBottom=len(prior),
            retained=kept,
            retainedPct=ratio(kept, len(prior), 100),
            repeated30=len(old_stress & stressed),
            oldOver30=len(old_stress),
        )
    return result


def summarize(seed, arm, y, days, people, prev):
    def total(k):
        return sum(int(d[k]) for d in days)

    rows = {
        kind: sorted(
            [p for p in people if p["group"] == kind], key=lambda p: int(p["person"])
        )
        for kind in ("adult", "child")
    }
    assert [int(p["person"]) for p in rows["adult"]] == list(range(100))
    assert len({p["person"] for p in people}) == len(people)
    result = dict(seed=seed, arm=arm, year=y)
    for kind, group in rows.items():
        for k in ("days", "zero", "gap", "week"):
            col = kind + k.title()
            result[col] = total(col)
            assert result[col] == sum(int(p[k]) for p in group)
        result[kind + "Pct"] = ratio(total(kind + "Zero"), total(kind + "Days"), 100)
        result[kind + "GapPerDay"] = ratio(total(kind + "Gap"), total(kind + "Days"))
        result[kind + "Longest"] = max((int(p["longest"]) for p in group), default=0)
        result[kind + "EverZero"] = sum(int(p["zero"]) > 0 for p in group)
    assert len(days) == 360 and all(int(d["year"]) == y for d in days)
    assert all(
        int(d["opening"]) + int(d["revenue"]) - int(d["spending"])
        == int(d["fund"])
        >= 0
        for d in days
    )
    assert total("adultDays") == 36000
    assert total("childZero") == total("childAbsent") + total("childFailed") + total(
        "childOther"
    )
    assert sum(int(p["worked"]) for p in people) == total("employed")
    assert total("recovered") == sum(int(p["got"]) for p in people) == total("cost")
    for k in (
        "childAbsent",
        "childFailed",
        "childOther",
        "employed",
        "recovered",
        "cost",
        "revenue",
        "spending",
        "dividend",
        "waste",
    ):
        result[k] = total(k)
    assert int(days[0]["opening"]) + total("revenue") - total("spending") == int(
        days[-1]["fund"]
    )
    result.update(
        publicMin=min(int(d["fund"]) for d in days),
        publicEnd=int(days[-1]["fund"]),
        costSharePct=ratio(total("cost"), total("spending"), 100),
        living=round(mean(float(d["living"]) for d in days), 4),
        giniEnd=float(days[-1]["gini"]),
        price=round(total("price") / 360, 3),
    )
    if "eligible" in days[0]:
        for d in days:
            calculated = (
                (int(d["waste"]) + int(d["recovered"]))
                * ARMS[arm]["recovery_percent"]
                // 100
            )
            assert calculated == int(d["usable"])
            assert int(d["recovered"]) == min(
                int(d["eligible"]), calculated, int(d["atMarket"])
            )
            assert int(d["childPacks"]) <= min(
                int(d["recovered"]), int(d["childEligible"])
            )
        assert sum(int(p["got"]) for p in rows["child"]) == total("childPacks")
        assert total("recovered") + total("unstocked") + total("unfunded") == total(
            "eligible"
        )
        for k in (
            "eligible",
            "childEligible",
            "childPacks",
            "shortSupply",
            "shortFunds",
            "unfunded",
            "unstocked",
        ):
            result[k] = total(k)
        result.update(
            # Weight each date by its own lottery. A single pool across days is misleading.
            expectedChildPacks=round(
                sum(
                    int(d["childEligible"]) * int(d["recovered"]) / int(d["eligible"])
                    for d in days
                    if int(d["eligible"])
                ),
                3,
            ),
            noSupplyChildZero=sum(
                int(d["childZero"]) for d in days if int(d["usable"]) == 0
            ),
            tightChildZero=sum(
                int(d["childZero"]) for d in days if int(d["shortSupply"])
            ),
            noSupplyDays=sum(int(d["usable"]) == 0 for d in days),
            childWinPct=ratio(total("childPacks"), total("childEligible"), 100),
            adultWinPct=ratio(
                total("recovered") - total("childPacks"),
                total("eligible") - total("childEligible"),
                100,
            ),
            childSharePct=ratio(total("childPacks"), total("recovered"), 100),
            eligibleSharePct=ratio(total("childEligible"), total("eligible"), 100),
            fundAtMarketMin=min(int(d["atMarket"]) for d in days),
        )
    result.update(mobility(rows["adult"], prev))
    return result, rows["adult"]


def build(folder):
    manifest = json.loads((folder / "manifest.json").read_text("utf8"))
    assert manifest["seeds"] == list(SEEDS) and manifest["settings"] == ARMS
    frozen = folder / "frozen-source.zip"
    if frozen.exists():
        print("核验 0.11 封存源码与原始清单", frozen)
        with ZipFile(frozen) as archive:
            for name, digest in manifest["hashes"].items():
                entry = "town/" + name if name.endswith(".py") else name
                if hashlib.sha256(archive.read(entry)).hexdigest() != digest:
                    raise ValueError("archived source mismatch: " + name)
    else:
        for name, digest in manifest["hashes"].items():
            path = ROOT / "town" / name if name.endswith(".py") else ROOT / name
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError("source mismatch: " + name)
    results = []
    for seed in SEEDS:
        shocks = None
        for arm in ARMS:
            days = list(records(folder / f"daily-{seed}-{arm}.csv"))
            people = list(records(folder / f"people-{seed}-{arm}.csv"))
            assert [int(r["day"]) for r in days] == list(range(1, 1081))
            assert all(
                int(r["seed"]) == seed and r["arm"] == arm for r in days + people
            )
            assert all(d["fund"] == n["opening"] for d, n in zip(days, days[1:]))
            events = [(d["shock"], d["shockStart"], d["shockEnd"]) for d in days]
            if shocks is not None and events != shocks:
                raise ValueError(("shock mismatch", seed, arm))
            shocks = events
            previous = None
            for y in (1, 2, 3):
                summary, previous = summarize(
                    seed,
                    arm,
                    y,
                    days[360 * (y - 1) : 360 * y],
                    [p for p in people if int(p["year"]) == y],
                    previous,
                )
                results.append(summary)
    return results


def export_endpoints(rows, folder):
    names = {
        "base": "原规则",
        "flex": "仅错峰",
        "half": "错峰加半量回收",
        "full": "错峰加全量回收",
    }
    columns = {
        "seed": "种子",
        "arm": "制度",
        "adultDays": "成人人日",
        "adultZero": "成人零餐人日",
        "adultPct": "成人零餐率（%）",
        "adultGapPerDay": "成人日均距三餐缺口",
        "childDays": "儿童人日",
        "childZero": "儿童零餐人日",
        "childPct": "儿童零餐率（%）",
        "childGapPerDay": "儿童日均距三餐缺口",
        "adultLongest": "成人最长连续零餐天数",
        "childLongest": "儿童最长连续零餐天数",
        "childWeek": "儿童连续第七天起零餐人日",
        "childEligible": "儿童符合回收条件人次",
        "childPacks": "儿童领取份数",
        "expectedChildPacks": "逐日等概率下儿童期望份数",
        "tightChildZero": "回收供给不足日儿童零餐人日",
        "noSupplyChildZero": "无可用余货日儿童零餐人日",
        "shortSupply": "回收供给不足天数",
        "unstocked": "供给不足少发份数",
        "unfunded": "预算不足少发份数",
        "cost": "处理费（模拟币）",
        "costSharePct": "处理费占公共支出（%）",
        "publicEnd": "年末公共余额（模拟币）",
        "dividend": "全年公共返还（模拟币）",
        "employed": "受雇人日",
        "living": "创始人生活分",
        "giniEnd": "期末基尼",
        "rho": "前后年末净资产秩相关",
        "prevBottom": "上年末底部人数",
        "retained": "仍在底部人数",
        "retainedPct": "底部留存率（%）",
        "over30": "成人全年零餐至少30天人数",
        "repeated30": "连续两年各零餐至少30天人数",
        "prevBottomZeroPct": "上年末底部组零餐率（%）",
        "otherZeroPct": "其余创始人零餐率（%）",
    }
    translated = []
    for r in rows:
        row = {title: r.get(k, "") for k, title in columns.items()}
        row["制度"] = names[r["arm"]]
        translated.append(row)
    save("third-year-zh.csv", translated, folder)


def report(folder):
    results = build(folder)
    # Blank fields indicate that a lottery was not offered, not a zero-denominator rate.
    fields = list(dict.fromkeys(k for r in results for k in r))
    save("annual.csv", [{k: r.get(k, "") for k in fields} for r in results], folder)
    endpoints = [r for r in results if r["year"] == 3]
    export_endpoints(endpoints, folder)
    metrics = [
        "adultPct",
        "childPct",
        "adultGapPerDay",
        "childGapPerDay",
        "adultWeek",
        "childWeek",
        "employed",
        "living",
        "giniEnd",
        "rho",
        "retainedPct",
        "repeated30",
        "dividend",
        "cost",
    ]
    diffs = []
    for seed in SEEDS:
        group = {r["arm"]: r for r in endpoints if r["seed"] == seed}
        for arm, ref in [("flex", "base"), ("half", "flex"), ("full", "flex")]:
            row = dict(seed=seed, arm=arm, reference=ref)
            for k in metrics:
                a, b = group[arm][k], group[ref][k]
                row[k] = round(a - b, 6) if "" not in (a, b) else ""
            diffs.append(row)
    save("differences.csv", diffs, folder)
    averages = []
    for y in (1, 2, 3):
        for arm in ARMS:
            group = [r for r in results if r["year"] == y and r["arm"] == arm]
            item = dict(year=y, arm=arm)
            for k in metrics:
                item[k] = (
                    round(mean(r[k] for r in group), 6)
                    if all(r[k] != "" for r in group)
                    else ""
                )
            averages.append(item)
    save("means.csv", averages, folder)
    print(
        "Checked 16 paths, 17280 days, 48 annual summaries and all matched shock schedules."
    )


if __name__ == "__main__":
    report(OUT if (OUT / "manifest.json").exists() else ROOT / "results" / "holdout10")
