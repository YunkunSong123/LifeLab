# LifeLab · 首轮交友实验运行包

在此目录双击 **Legacy.cmd** 或运行 `python start.py`。Python 3.11+，只使用标准库。本机已用 Python 3.14 验证。启动器默认离线，不需要部署 GitHub、SuperAgent 或本地大模型。

## 首次接入

选择 3 → flash → 1，核对估价和调用上限，确认后在本地终端隐藏输入 API Key。密钥只在该进程中使用，不写入配置。若提前设置环境变量则跳过输入。不要在聊天、源码或命令行参数中粘贴密钥。需要能隐藏输入的交互式终端。

|启动器|模型名|读取的环境变量|
|---|---|---|
|flash|deepseek-flash|DEEPSEEK_API_KEY|
|pro|deepseek-v4-pro|DEEPSEEK_API_KEY|
|qwen|qwen-plus-2025-12-01|DASHSCOPE_API_KEY 与 DASHSCOPE_WORKSPACE_ID（北京）|

接入流程建议先单次连通，再选 2 做 100 份结构检查，首答至少 98 份合法再选 3 跑两席位七天。100 题由五类模板各 20 个变化组成，不能当作心理测量量表。单测模拟返回，不能代替真实平台鉴权。DeepSeek 关闭思考，千问关闭 enable_thinking。均请求 JSON、限制输出 320 Token。若平台已变更模型或价格，在 lifelab/policy.py 的 MODELS 中核实并更新，另开输出目录。

- [DeepSeek 定价](https://api-docs.deepseek.com/zh-cn/quick_start/pricing) 及 [Chat Completions](https://api-docs.deepseek.com/zh-cn/api/create-chat-completion)
- [百炼定价](https://help.aliyun.com/zh/model-studio/model-pricing) 及 [模型接口](https://help.aliyun.com/zh/model-studio/qwen-api-reference)

## 命令行

在本目录运行。默认种子 42。不要让两个进程共用同一输出目录。相同配置运行到最后完成日后重用现有结果；想独立重跑请换目录。

```powershell
python -m unittest -v
python -m lifelab
python -m lifelab --population 100 --warmup 90 --days 90 --arms ABCD --out runs/benchmark
python sweep.py --seeds 10
```

sweep.py 是纯本地预演，三进程，种子从 42 开始，只写 runs/sweep.json。正式 CLI 逐日写盘。下列前两条会真实付费，须先设置进程环境变量，并检查供应商预算。第三条回放不联网，不需要密钥。示例 20 人×7 天×4 组，共 560 次首请求。

```powershell
python -m lifelab --provider flash --quiz --allow-api --budget 1 --limit 110 --out runs/flash100
python -m lifelab --provider flash --remote 20 --arms ABCD --allow-api --budget 5 --limit 600 --out runs/pilot
python -m lifelab --provider flash --remote 20 --arms ABCD --replay runs/pilot --out runs/replay
```

预算按整个目录累计，增加 --limit 或 --budget 可从已完成日续跑。请求前按请求字节数加余量和最高输出预留，按返回用量、高峰未缓存价估算；无回执保留预留，并不等于实际扣费。部分失败最多再请求一次；认证、配额或限流等错误直接停止。计费不明要先对账。超出 2% 回退阈值时停止该批，另开目录排查。不要将失败批次用于推断。回放校验源码、配置及请求哈希。不要共享含原始响应的日志。

## 看结果

- summary.json 有席位、期初跨组可用人对数、四组新增互认率 rate、当前活跃友谊、偏好调整触发次数和事件哈希。没有至少 7 天预热时身份样本不足，rate 为 null，不能当成零。B-A 为比例差，乘 100 得百分点。
- initial 为规则预热，A/C 在住区及班次类别内优先配对，B/D 全镇随机混编。C/D 从不同伙伴的近 90 天最近体验估计身份项，排除当前伙伴并收缩；A/B 关闭此项。每周重配，双方选择社交才见面，互相提名才建友谊，56 天无主动活动休眠。
- 各组 day-*.json 有分钟日程、候选评分、行动、收支及商品流；state.json 为最后完成日快照。config.json 记录版本摘要与参数。calls.jsonl 为预留和响应流水，同一 ticket 以最后一条为准；meter.json 为汇总。回放的 meter 复述原始账本，不代表再次扣费。
- 扩展策略使用 lifelab.world.step(world, arm, policy, seats)。policy(observation, label) 只返回与 plans 编号严格一致的 0–100 整数字典；label 只用于追踪，远程模型不接收。服务端不允许写入资金或关系。新策略若是不受信任的本地程序，需另做进程隔离。

## 仿真边界

本版用于验证环境和决策接口。成人固定队列，合成雇主和雇员，六种岗位、八项活动、固定班次及朋友转岗线索；托育以名额和提前换班简化，未配置独立儿童。生产单位统一折算，一个有初始预算的机构按每件 13 采购剩余产出。不是自由竞争或自然形成阶级的经济体。长程超出采购资金时需另行设计闭环，不能直接外推。情绪和生活条件为日级近似，固定八小时睡眠，成长只看三天兴趣活动。规则人格使用社交倾向与兴趣。没有完整的大五、主观阶级访谈、恋爱生育、继承、企业清算或开放聊天。四组差值仅检验机制，不是人类社会的因果证据。

DeepSeek SuperAgent 是可选开发工具，不在居民推理路径上。项目不自动创建云端仓库或发送数据。只有明确开启真实 API 时才会发送个体的合成观察。
