# LifeLab · 青禾镇 0.34

青禾镇是一个用 Python 编写的多智能体社会模拟环境。居民在有限的时间和预算里安排工作、吃饭、社交与休息。0.34 研究转岗培训结束后能否复工、个人休闲选择能否落实，以及付费演出如何占用晚间时间。

[实验协议](protocol34.md) · [正式配置](plan/formal34.json) · [GitHub](https://github.com/YunkunSong123/LifeLab) · [Hugging Face](https://huggingface.co/spaces/YunkunSong/LifeLab)

## 离线运行

在项目根目录用 Python 3.14 执行以下命令。测试使用模拟回复，无需 API 密钥。

```sh
python -B -X utf8 -m unittest test_daily40 test_return40 test_launch40 test_monitor40
```

用 `python -B -X utf8 -m town.server --open` 启动基础模拟控制台，浏览器访问 http://127.0.0.1:8772 。按 Ctrl+C 停止。基础控制台与 0.34 正式实验使用不同的存档和入口。

## 研究范围

- [每日活动](town/daily40.py)、[启动与核验](town/launch40.py)、[离线模拟示例](test_daily40.py)。
- 正式方案为两个世界各 100 位初始居民，每个世界计划运行 1,080 天。发布时世界一已结算 185 天，世界二完成入镇，实验已暂停。
- 本仓库提供源码、测试、协议和实验配置。历史协议中的 runs、results、output 路径和监控地址指向研究者的本地记录。公开版不含原始账本、对话、数据库、密钥或模型权重，无法直接续跑或重放已暂停的世界。
- 正式启动与真实模型验证依赖历史核验材料和外部 API，可能产生费用。请勿提交密钥。Hugging Face Space 仅展示使用说明和源码入口。

完整测试集还包含历史回放。缺少本地封存文件时，test_decision31、test_session33、test_social30 和 test_food14 共会报告 5 个错误。
