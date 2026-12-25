"""Apply the estimator to the actual numbered 0.47 prompts, never to counterfactual choices."""

from .. import admit21, policy
from ..v46.report import verified
from ..v47 import study as historical
from .analysis import Positions
from .study import OUTPUT


def main():
    spec, jobs = historical.prepare(admit21.plan21())
    rows, proof = verified(historical.FOLDER, historical.OUTPUT)
    if proof["manifest"] != policy.fingerprint(spec):
        raise ValueError("历史题面指纹发生变化")
    tasks = {key: task for key, _, task, _ in jobs if "/codes/" in key}
    positions = Positions()
    for row in rows:
        if row["variant"] != "codes":
            continue
        key = "/".join([row["resident"], "work", "codes", row["order"], row["model"]])
        task = tasks.pop(key)
        for kind, field in (("work", "pick"), ("leisure", "leisure")):
            order = getattr(task, kind)
            selected = row.get(field) if row["valid"] else None
            if selected is not None and (
                row[kind + "Count"] != len(order) or row[kind + "Rank"] != order.index(selected) + 1
            ):
                raise ValueError("历史展示位置与记录不符 " + key)
            positions.add(task.model, kind, order, selected)
    if tasks or sum(cell["offered"] for cell in positions.ranks.values()) != 800:
        raise ValueError("缺少原编号对照题")
    result = positions.write(OUTPUT / "historical47")
    print("0.47 原编号诊断样本", result["coverage"])


if __name__ == "__main__":
    main()
