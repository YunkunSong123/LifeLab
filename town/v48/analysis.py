"""Descriptive position standardization for explicit choices, never realized outcomes."""

import csv
import json
from collections import Counter, defaultdict
from statistics import mean

from .. import engine

NAMES = {"pass": "本次不参与", "crew": "设备与招工", "seek": "求职"}
NAMES.update({f"job{i}": name for i, name in enumerate(engine.JOBS)})


def write_orders(directory):
    """Readable companion to the replay record. Keep failures without counting them."""
    with (
        (directory / "逐次顺序.jsonl").open(encoding="utf8") as source,
        (directory / "逐次顺序.csv").open("w", encoding="utf-8-sig", newline="") as target,
    ):
        writer = csv.writer(target)
        writer.writerow(
            [
                "世界",
                "天",
                "居民",
                "模型",
                "时段",
                "第几次作答",
                "网络重试序号",
                "状态",
                "工作顺序及编号",
                "工作选择",
                "工作位置",
                "休闲顺序及编号",
                "休闲选择",
                "休闲位置",
            ]
        )
        for line in source:
            record = json.loads(line)
            seed, day, actor, slot, attempt, *network = record["key"].split("/")
            answers = record["choice"] or {}
            status = "采用" if answers else "未采用"
            fields = [
                seed,
                day,
                actor,
                record["model"],
                "工作" if slot == "work" else "晚市",
                attempt,
                network[-1] if network else 0,
                "传输异常" if record["transportError"] else status,
            ]
            for kind in ("work", "leisure"):
                labels = [
                    f"{NAMES.get(item, item)}({code})"
                    for item, code in record["order"].get(kind, [])
                ]
                answer = answers.get(kind, {})
                selected = answer.get("item")
                fields.extend(
                    [" → ".join(labels), NAMES.get(selected, selected), answer.get("rank")]
                )
            writer.writerow(fields)


class Positions:
    """One observation per offered menu, including offers with no valid choice."""

    def __init__(self):
        self.cells = {}
        self.ranks = defaultdict(Counter)

    def add(self, model, kind, order, selected):
        size = len(order)
        if not size or len(set(order)) != size or (selected is not None and selected not in order):
            raise ValueError("展示顺序或所选项目无效")
        group = self.ranks[model, kind]
        group["offered"] += 1
        if selected is not None:
            group["valid"] += 1
            rank = order.index(selected) + 1
            group["first"] += rank == 1
            group["topThree"] += rank <= 3
            group["expectedFirst"] += 1 / size
            group["expectedThree"] += min(3, size) / size
        for index, item in enumerate(order):
            key = model, kind, item, size
            if key not in self.cells:
                self.cells[key] = [[0] * size for _ in range(3)]
            shown, valid, hits = self.cells[key]
            shown[index] += 1
            valid[index] += selected is not None
            hits[index] += selected == item

    def balance(self):
        result = defaultdict(Counter)
        for (_, kind, _, size), (shown, _, _) in self.cells.items():
            group = result[kind]
            total = sum(shown)
            gap = max(shown) - min(shown)
            group["options"] += total
            group["groups"] += 1
            group["withinOne"] += gap <= 1
            group["maxGap"] = max(group["maxGap"], gap)
            group["deviation"] += sum(abs(n - total / size) for n in shown) / 2
        return {
            kind: dict(group, relativeDeviation=group["deviation"] / group["options"])
            for kind, group in result.items()
        }

    def summary(self):
        totals = defaultdict(Counter)
        for (model, kind, item, _), (shown, valid, hits) in sorted(self.cells.items()):
            cell = totals[model, kind, item]
            n = sum(valid)
            cell["offered"] += sum(shown)
            cell["n"] += n
            cell["hits"] += sum(hits)
            if all(valid):
                # Equal weight for ranks inside a width, observed weight for
                # widths. Do not assign a zero response to an unobserved rank.
                adjusted = mean(h / count for h, count in zip(hits, valid, strict=True))
                cell["covered"] += n
                cell["coveredHits"] += sum(hits)
                cell["standardized"] += n * adjusted
                cell["sparsestRank"] = min(cell.get("sparsestRank", n), min(valid))
        rows = []
        for (model, kind, item), cell in sorted(totals.items()):
            n, covered = cell["n"], cell["covered"]
            adjusted = cell["standardized"] / covered if covered else None
            rows.append(
                {
                    "模型": model,
                    "菜单": kind,
                    "选项ID": item,
                    "选项": NAMES.get(item, item),
                    "展示": cell["offered"],
                    "有效": n,
                    "选中": cell["hits"],
                    "原始选择率": cell["hits"] / n if n else None,
                    "全样本位置校正率": adjusted if covered == n else None,
                    "可比有效数": covered,
                    "覆盖率": covered / n if n else None,
                    "可比位置最少样本数": cell.get("sparsestRank"),
                    "可比原始率": cell["coveredHits"] / covered if covered else None,
                    "可比位置校正率": adjusted,
                }
            )
        return rows

    def detail(self):
        for (model, kind, item, size), (shown, valid, hits) in sorted(self.cells.items()):
            for index in range(size):
                yield {
                    "模型": model,
                    "菜单": kind,
                    "选项ID": item,
                    "选项": NAMES.get(item, item),
                    "菜单长度": size,
                    "位置": index + 1,
                    "展示": shown[index],
                    "有效": valid[index],
                    "选中": hits[index],
                    "选择率": hits[index] / valid[index] if valid[index] else None,
                }

    def preferences(self):
        for (model, kind), cell in sorted(self.ranks.items()):
            n = cell["valid"]
            yield {
                "模型": model,
                "菜单": kind,
                "展示": cell["offered"],
                "有效": n,
                "缺失": cell["offered"] - n,
                "首位率": cell["first"] / n if n else None,
                "均匀选择首位率": cell["expectedFirst"] / n if n else None,
                "前三率": cell["topThree"] / n if n else None,
                "均匀选择前三率": cell["expectedThree"] / n if n else None,
            }

    def write(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        summary = self.summary()
        for name, rows in (
            ("选择率", summary),
            ("各位置明细", list(self.detail())),
            ("位置偏好", list(self.preferences())),
        ):
            if not rows:
                raise ValueError("没有可分析的展示记录")
            with (folder / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)
        coverage = {}
        for kind in ("work", "leisure"):
            group = [row for row in summary if row["菜单"] == kind]
            coverage[kind] = {
                "options": len(group),
                "complete": sum(row["全样本位置校正率"] is not None for row in group),
                "partialOrComplete": sum(row["可比有效数"] > 0 for row in group),
            }
        report = {"balance": self.balance(), "coverage": coverage}
        (folder / "汇总.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), "utf8")
        return report
