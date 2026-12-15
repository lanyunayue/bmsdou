# Bmsdou — BMS 继电器采集板设计风险前置筛查 Agent

> 嘉立创「AI 驱动硬件开发工具生态热身赛」参赛项目 · AI Agent 赛道
> 话题标签：`#嘉立创EDA AI生态热身赛` `#嘉立创EDA CLI API AI硬件开发工具生态热身赛`

**一句话定位**：通用 DRC 只查几何，Bmsdou 查"电气隐患"——以嘉立创 EDA CLI / .eprj3 为统一数据源，用确定性规则引擎 + LLM Agent 调度，把 BMS 继电器采集板的采样漏电流、继电器吸收、高压爬电、休眠漏电、采样 SI 五大类高频隐患，在送样前拦下来，每条结论带可人工复核的证据链。

## 目标验收表（预注册 · 2026-12-09 立项时写死，不许事后改口径）

| # | 立项目标 | 验收口径 | 状态 |
|---|---|---|---|
| 1 | 五大规则模块 | BOM 裕量 / 拓扑网表 / 高压隔离 / 布局 SI / 低功耗通路，各自可运行，规则 YAML 可配置 | ✅ 27 条规则 |
| 2 | 证据链反幻觉架构 | 每条风险结论携带证据对象（器件参数/网络名/坐标/数值）+ 复现命令；LLM 不下裸结论 | ✅ 规则层 + 多模型适配层 prompt 双重落实（禁止改结论，见 `docs/multi-model.md`） |
| 3 | EDA 真实接入 | 全链路走真实 `lceda-pro` CLI + `.eprj3`，`format validate` 通过，无预设假结果 | ✅ 在线读板 + 真机回写均跑通（`reports/bms-risk-board/apply-log.json`） |
| 4 | 可运行测试案例 | ≥3 个，含安装步骤 / 运行命令 / 预期结果 | ✅ 见 `docs/quickstart.md`（555 练习板 / 风险版 / 整改版） |
| 5 | 风险版检出率 | ≥95%（ground-truth 埋点 ≥20，评测脚本核算） | ✅ 96.4%（27/28） |
| 6 | 误报率 | ≤10% | ✅ 0.0%（0/31） |
| 7 | 整改版清零率 | 100% | ✅ 100%（0 条结论） |
| 8 | 异常输入容错 | 全链路零崩溃，优雅报错（演示视频含此演示） | 🔶 代码层达标（147 例测试含 10 项异常路径 + CLI 分类实测）；演示视频待阶段 6 |
| 9 | 多模型兼容 | ≥5 家厂商同版本同套样例实测，见 `docs/multi-model.md` | 🔶 5 家适配框架 + 反幻觉 prompt + 一键实测脚本就绪（9 例单测）；真实实测待用户侧 API Key，不伪造 |
| 10 | 演示视频 | 使用场景 + 操作演示（含异常处理）+ 对照立项目标逐项核验 | ⬜ |
| 11 | 连续提交 | 建仓起真实、连续 commit（建仓须待主办方审核通过），无临近截止一次性上传 | 🔶 远程 16 个真实 commit 可见，持续提交中 |
| 12 | 泛化验证 | 选取立创开源广场开源工程，全链路可跑通（立项承诺） | 🔶 异质工程（官方 555 练习板）全链路跑通、证据固化；开源广场工程待用户侧登录补充，不伪造 |

## 边界声明

只做静态图纸（原理图/PCB 数据）风险筛查；**不替代**测试台实测、热/EMC 仿真与安规认证；整改建议须由工程师确认后执行，自动回写前逐项可预览。

## 来源声明与合规

本仓库**全部代码为参赛期间新写**，不包含任何赛前项目代码（反"换壳"自查）；开源项目（如 OpenAI Codex CLI，Apache-2.0）仅作设计参考，未复制其源码，详见 `THIRD-PARTY.md`。

## 快速开始（开发中，随阶段更新）

```bash
# 环境：Python 3.13+ / 嘉立创 EDA 专业版 4.1.126+（CLI 随客户端自带）
git clone <本仓库>
cd bmsdou

# ⚠️ 建 venv 锁解释器：默认 python 可能没装 PyYAML，会导致测试假挂 16 项
C:/Python314/python.exe -m venv .venv       # Windows；Linux/macOS 用 python3
.venv/Scripts/python -m pip install -r requirements.txt   # Linux/macOS: .venv/bin/python
# 下面所有 python 命令均指 .venv 里的解释器

# 单测（标准库 unittest，一键全绿）
python run_tests.py

# 规则引擎加载期自测（规则声明完整性 + 安规锁 + 双板跑通）
python -m bmsdou.rules.selftest

# 对双板 ground-truth 核算真实指标（检出率 / 误报率 / 清零率）
python -m bmsdou.evaluate

# 审查（Agent 调度 → 规则判定 → 坐标定位 → 聚簇 → 双格式报告）
set PYTHONPATH=src
python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --out reports/bms-risk-board

# SARIF 2.1.0 输出（结论进 GitHub Code Scanning / VS Code 等通用工具链）
python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json \
  --out reports/bms-risk-board --sarif reports/bms-risk-board/report.sarif

# 单条规则证据回放（只打印，不覆盖整板报告）
python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule isolation.opto_common_ground

# 整改计划（干跑验证）与真机回写
python -m bmsdou fix boards/bms-risk-board/ground-truth-manifest.json \
  --plan-out reports/bms-risk-board/fix-plan.json --plan-md reports/bms-risk-board/fix-plan.md
python -m bmsdou fix boards/bms-risk-board/ground-truth-manifest.json \
  --apply build/fixdemo/bms-risk-board.eprj3 --log reports/bms-risk-board/apply-log.json

# 工程豁免（可选）：默认读仓库根 waivers.yaml；--no-waivers 可全部忽略
python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --no-waivers

# 报告快照：确认口径变更为预期后显式更新
python tools/update_snapshots.py
```

三个可运行案例（含安装、命令与预期输出）见 [`docs/quickstart.md`](docs/quickstart.md)。

报告自带两枚指纹——**规则集 sha256**（规则源码 + 器件库 + 阈值配置）与**输入 sha256**，
配合同一条复算命令，任何人都能验证「这份结论是哪一版代码、对哪一份数据跑出来的」。
规则或器件库改动会被 `tests/test_snapshot.py` 的快照比对先行拦下，不靠人记。

## 目录结构

```
repo/
  docs/
    roadmap.md          开发路线图（阶段计划 + 测试门）
    agent.md            阶段 4：调度 / 定位 / 聚簇口径
    report-format.md    阶段 4：报告字段与证据链格式
    fix-flow.md         阶段 4：整改计划 + 干跑验证 + 真机回写流程
    waiver.md           工程豁免口径（责任人 / 到期日 / 安全关键拒绝）
    quickstart.md       三个可运行案例（安装 / 命令 / 预期输出）
    rules/              五大规则模块机理文档（阶段 3）
    RULE_INDEX.md       27 条规则权威清单（从 descriptor 自动生成，勿手改）
    multi-model.md      多模型实测记录（阶段 5：框架就绪，实测待 Key）
    generalization.md   泛化验证（异质工程全链路 + 开源广场工程待补）
    generalization-evidence.json  泛化验证结构化证据（可逐字段核对）
  boards/               .eprj3 演示工程：风险版 / 整改版 + ground-truth manifest
  tools/eda/            阶段 1 建板工具：CLI 封装、原理图生成器、截图与自洽校验
  tools/gen_rule_docs.py       规则清单生成器（--check 校验是否最新）
  tools/probe_models.py        多模型一键实测矩阵（读环境变量 Key）
  tools/generalization_check.py 泛化验证（任意工程全链路 + 结构化证据）
  tools/update_snapshots.py    报告快照更新（仅在确认口径变更为预期时使用）
  waivers.example.yaml  工程豁免模板
  tests/snapshots/      双板报告规范化快照（防口径漂移）
  src/bmsdou/
    cli/                CLI 封装：版本握手 / 超时 / 降级上报 / 异常分类
    models.py           结构化数据模型（器件 / 网络 / 引脚 / 走线 / 图页）
    parser/             工程索引解析、manifest 基线解析、在线回读解析
    rules/              规则引擎（阶段 3R）：器件库 / 电路分析底座 / 证据模型 / 优先级链 / 五大模块
    rules/waiver.py     工程豁免：责任人 / 到期日 / 安全关键拒绝
    agent/              阶段 4：画像 / 调度 / 坐标定位 / 风险聚类 / 审查编排
    agent/llm.py        阶段 5：多模型适配层（OpenAI 兼容 + 反幻觉 prompt）
    report/             阶段 4：Markdown + JSON 双格式报告 + 溯源指纹 + 快照
    report/sarif.py     阶段 5：SARIF 2.1.0 输出（结论进通用工具链）
    fix/                阶段 4：整改计划 / 干跑验证 / 真机回写与回读校验（含幂等跳过）
    cli/main.py         命令行入口：review / fix / doctor
    evaluate.py         双板指标评测脚本（检出率 / 误报率 / 清零率）
    errors.py           异常三件套：缺失 / 损坏 / 版本不容 + CLI 不可用 / 会话失效 / 超时
  tests/                147 例单测（模型 / 索引 / manifest / CLI / 在线解析 / 规则引擎 / SARIF / 多模型 / 幂等 / 文档一致性 / 异常路径）
  requirements.txt      运行依赖（阶段 3 起唯一第三方：PyYAML）
  run_tests.py          一键测试入口
  LICENSE / THIRD-PARTY.md
```

## 许可证

MIT，见 [LICENSE](LICENSE)。
