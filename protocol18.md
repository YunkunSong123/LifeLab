# LifeLab 0.18 统一直接回答

本轮沿用 [0.17](protocol17.md) 的 E 组完整提示、账本与日程预览、编号、题序、首答评分和重试规则。每款 460 个窗口，五款共 2,300 个。题目已用过，只用于工程复测。原 A–E 组的历史成绩单独保留。五款通过才可申请短试，独立研究结论仍需新题验证。

准入复测和居民决策统一使用 [api8b.json](plan/api8b.json)。每次输出上限 256 个词元，温度 0.4，要求 JSON。Qwen3 与 DeepSeek R1 请求 enable_thinking=false，省略 thinking_budget。Granite 请求 reasoning.effort=none。Ministral 和 Llama 保持普通对话。禁用渠道回退，禁止以隐藏推理文本代替关闭推理。

如回执包含推理内容、推理词元或输出超限，停止该批次，禁止把异常响应计入通过成绩。R1 的关闭能力尚未实测，含 R1 的批次优先串行核验，要求每次成功响应明确返回整数 reasoning_tokens=0，缺失也暂停。服务商仍可能不披露内部计算。旧版在线入口停用，保留历史复算。真实请求须另行授权，沿用 15 元估算保护线，不会自动开始短试或正式实验。

用 `python -m town.trial18 check` 校验冻结记录，`python -m town.trial18 offline` 离线演练。真实答卷在 runs/trial18，复算用 `python -m town.trial18 report`。离线模拟的零计数只用于验证程序。
