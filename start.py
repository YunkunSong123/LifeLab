"""Interactive launcher. Never persist credentials or put them in process arguments."""

import os
import sys
from datetime import datetime
from getpass import getpass
from pathlib import Path
from uuid import uuid4

from lifelab.__main__ import main
from lifelab.policy import MODELS, read


def launch():
    os.chdir(Path(__file__).resolve().parent)
    print("LifeLab | 单机实验室\n1 离线七天   2 离线四组   3 真实接口试跑")
    option = input("请选择 [默认 1] > ").strip() or "1"
    out = Path("runs") / (
        datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:5]
    )
    args = ["--out", str(out)]
    if option == "2":
        args.extend(
            ["--population", "100", "--arms", "ABCD", "--warmup", "90", "--days", "90"]
        )
    elif option == "3":
        provider = input("模型 flash / pro / qwen [flash] > ").strip() or "flash"
        if provider not in MODELS:
            raise SystemExit("模型不在支持列表")
        mode = (
            input(
                "1 单次连通测试   2 百题检查   3 七天小镇（2 个模型席位） [1] > "
            ).strip()
            or "1"
        )
        limits = {"1": ("0.1", "1"), "2": ("3", "110"), "3": ("1", "16")}
        if mode not in limits:
            raise SystemExit("未选择测试")
        budget, limit = limits[mode]
        if mode == "1":
            args.extend(["--days", "1", "--remote", "1"])
        elif mode == "2":
            args.append("--quiz")
        else:
            args.extend(["--remote", "2"])
        print(
            f"真实联网 {MODELS[provider][0]}，本批最多 {limit} 次请求，按预设费率预算 {budget} 元。"
        )
        print("供应商按实际用量收费。本地预算不能替代供应商限额。")
        if input("输入 API 开始，其他输入退出 > ").strip() != "API":
            return
        key = "DASHSCOPE_API_KEY" if provider == "qwen" else "DEEPSEEK_API_KEY"
        if provider == "qwen" and not os.getenv("DASHSCOPE_WORKSPACE_ID"):
            os.environ["DASHSCOPE_WORKSPACE_ID"] = input("北京 Workspace ID > ").strip()
        if not os.getenv(key):
            os.environ[key] = getpass(key + "（隐藏输入）> ").strip()
        args.extend(
            [
                "--provider",
                provider,
                "--budget",
                budget,
                "--limit",
                limit,
                "--allow-api",
            ]
        )
    elif option != "1":
        raise SystemExit("已退出")
    sys.argv = ["lifelab", *args]
    print("输出", out.resolve(), flush=True)
    main()
    summary = read(out / "summary.json")
    if "first_pass" in summary:
        print(
            "首答结构通过",
            summary["first_pass"],
            "/ 100",
            "达标" if summary["first_pass"] >= 98 else "未达标，停止扩量",
        )
    for arm in "ABCD":
        if arm in summary:
            row = summary[arm]
            print(
                f"{arm}  第 {row['day']} 天，活跃友谊 {row['friends']} 对，生活条件 {row['conditions']} 分"
            )
    if "meter" in summary:
        print(
            "计费估算（含未决请求）",
            summary["meter"]["yuan_including_unresolved"],
            "元",
        )


if __name__ == "__main__":
    launch()
