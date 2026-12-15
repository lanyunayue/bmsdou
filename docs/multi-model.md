# 多模型兼容实测记录

> 状态：**适配框架就绪，真实实测待用户侧 API Key**（更新于 2026-12-15）。
> 本项目不伪造通过记录：未配置 Key 的厂商一律如实标 `SKIP`。

## 架构契约（反幻觉）

多模型不是"让模型下结论"，而是模型只做三件事：**规则组合调度 / 机理解释 / 报告组织**。
结论全部来自确定性规则引擎，模型拿到的是已判定结论 + 证据对象，system prompt
明令禁止新增结论、改数字、臆造证据（`src/bmsdou/agent/llm.py` 的 `SYSTEM_PROMPT`）。
因此换任何一家模型都不会改变检出结论——模型只影响解释文案。

## 适配层（已就绪，单测覆盖）

统一 OpenAI 兼容 `chat/completions` 协议，标准库 urllib 零第三方依赖：

| 厂商 | 默认模型 | 环境变量 | base_url |
|---|---|---|---|
| DeepSeek | deepseek-chat | `DEEPSEEK_API_KEY` | https://api.deepseek.com/v1 |
| 通义 Qwen | qwen-plus | `DASHSCOPE_API_KEY` | https://dashscope.aliyuncs.com/compatible-mode/v1 |
| 智谱 GLM | glm-4-plus | `ZHIPU_API_KEY` | https://open.bigmodel.cn/api/paas/v4 |
| 月之暗面 Kimi | moonshot-v1-8k | `MOONSHOT_API_KEY` | https://api.moonshot.cn/v1 |
| 字节豆包 | doubao-pro-32k | `ARK_API_KEY` | https://ark.cn-beijing.volces.com/api/v3 |

单测覆盖：5 家预设完整、无 Key 降级不发网络、反幻觉 prompt 携带证据、
同套样例矩阵、HTTP/网络异常吞成降级（9 例全绿，见 `tests/test_llm.py`）。

## 一键实测（用户侧，需 API Key）

```bash
# 至少配一家（Key 只存本机环境变量，不进仓库）
set DEEPSEEK_API_KEY=sk-xxx          # PowerShell: $env:DEEPSEEK_API_KEY="sk-xxx"
set DASHSCOPE_API_KEY=sk-xxx
set ZHIPU_API_KEY=xxx
set MOONSHOT_API_KEY=sk-xxx
set ARK_API_KEY=xxx

python tools/probe_models.py --out docs/multi-model.md
```

脚本取风险版前 5 条已判定结论作同套样例，逐家调用并覆盖本文件的「实测矩阵」段。
官方加分口径：≥1 家实测通过即可，实测通过的厂商越多兼容性加分越多。

## review 默认路径：检测到 Key 就调用模型（阶段 6）

`python -m bmsdou review <board> --out <dir>` 不再需要额外开关：

- 检测到任一厂商 API Key → **自动调用**模型做机理解释（`--llm-provider` / `--llm-model` 可指定）
- 调用失败 → 显式降级，原因写进报告头与 `report.json` 的 `llm` 字段
- 一家 Key 都没配 → 报告头写「模型解释：跳过（未检测到任何厂商 API Key（…））」，**规则结论不受影响**
- `--no-llm` 可关闭

```
模型解释：跳过（未检测到任何厂商 API Key（DEEPSEEK_API_KEY / DASHSCOPE_API_KEY / ZHIPU_API_KEY / MOONSHOT_API_KEY / ARK_API_KEY））
板 bms-risk-board：结论 31 条（高 15 / 中 15 / 低 1），危险簇 17 个；规则 27 跑 / 0 跳
```

（上面是未配 Key 的机器上的真实输出；配了 Key 后会变成
`模型解释：deepseek / deepseek-chat ｜ 成功（31 条结论，N 字，N ms）`，
报告正文多一节「附录 · 模型机理解释（仅解释，不改结论）」。）

代码位置：`cli/main.py::_llm_explain`，单测 `tests/test_llm.py::ReviewLlmTest`（6 例，含无 Key/失败降级/成功/markdown 呈现）。

## 实测矩阵

（尚未运行。请在配好 Key 的机器上运行上面的命令生成；本占位不伪造结果。）
