"""Reconcile daily records before rendering the paired diagnostic table."""

from math import isclose

from .diagnose import save
from .report import ROOT, records
from .resilience_start import OUT, TOWNS, previous
from .resilience_trial import ARMS, LIMITED, summarize

NAMES = dict(
    control="错峰与半量回收",
    storage="加储备100份",
    health="加营养反馈",
    growth="加儿童成长",
    combined="三项全开",
    limited="加储备10份（事后）",
)


def check(folder, prefix, arms):
    daily = list(records(folder / (prefix + "daily.csv")))
    annual = list(records(folder / (prefix + "annual.csv")))
    assert len(annual) == len(TOWNS) * len(arms)
    assert len(daily) == len(annual) * 360
    for seed in TOWNS:
        original = previous(seed)
        for arm in arms:
            group = [r for r in daily if (r["arm"], int(r["seed"])) == (arm, seed)]
            assert [int(r["day"]) for r in group] == list(range(721, 1081))
            days = []
            for r in group:
                row = {k: (v if k == "arm" else float(v)) for k, v in r.items()}
                assert row["reserveOpen"] == (days[-1]["reserveClose"] if days else 0)
                assert row["reserveOpen"] + row["reserveStored"] == (
                    row["reserveExpired"] + row["reserveReleased"] + row["reserveClose"]
                )
                assert row["publicCost"] == (
                    row["recovered"] - row["reserveReleased"] + 2 * row["reserveStored"]
                )
                assert (
                    0
                    <= row["childFromBank"]
                    <= row["childReceived"]
                    <= row["recovered"]
                )
                if arm == "control":
                    old = original[int(row["day"]) - 1]
                    for k in (
                        "fund",
                        "adultZero",
                        "childZero",
                        "adultGap",
                        "childGap",
                        "living",
                        "gini",
                        "employed",
                        "waste",
                    ):
                        assert r[k] == old[k]
                days.append(row)
            summary = summarize(days)
            (result,) = [
                r for r in annual if r["arm"] == arm and int(r["seed"]) == seed
            ]
            for key, value in summary.items():
                if isinstance(value, str):
                    assert result[key] == value
                else:
                    assert isclose(float(result[key]), value, abs_tol=1e-5)
            yield result


def main():
    folder = OUT if (OUT / "daily.csv").exists() else ROOT / "results" / "audit12"
    group = list(check(folder, "", ARMS)) + list(check(folder, "limited-", LIMITED))
    rows = []
    for r in sorted(group, key=lambda r: r["seed"]):
        row = {"种子": r["seed"], "第三年制度": NAMES[r["arm"]]}
        for k, label in [
            ("adultZeroPct", "成人零餐率%"),
            ("childZeroPct", "儿童零餐率%"),
            ("adultGapPerDay", "成人日均缺餐"),
            ("childGapPerDay", "儿童日均缺餐"),
            ("adultWeek", "成人连续零餐第七天起人日"),
            ("childWeek", "儿童连续零餐第七天起人日"),
            ("reserveStored", "入库"),
            ("reserveReleased", "出库发放"),
            ("childFromBank", "儿童从储备领取"),
            ("reserveExpired", "过期"),
            ("reserveClose", "结存"),
            ("publicCost", "回收与保鲜费"),
            ("spendingShare", "费用占公共支出%"),
            ("adultHealth", "成人营养健康"),
            ("childHealth", "儿童营养健康"),
            ("readiness", "儿童学习准备度"),
            ("employed", "雇佣人日"),
            ("living", "创始人生活分"),
            ("giniEnd", "期末资产基尼"),
        ]:
            row[label] = r[k]
        count = int(r["reserveStored"])
        row["入库后过期比例%"] = (
            round(100 * int(r["reserveExpired"]) / count, 2) if count else ""
        )
        rows.append(row)
    save("summary-zh.csv", rows, folder)
    print("Verified 12 paths / 4320 world-days")


if __name__ == "__main__":
    main()
