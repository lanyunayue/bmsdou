# Bmsdou — 电气隐患整改 Agent（筛查 → 改版 → 复验 闭环）

> 嘉立创「AI 驱动硬件开发工具生态热身赛」参赛项目 · AI Agent 赛道
> 话题标签：`#嘉立创EDA AI生态热身赛` `#嘉立创EDA CLI API AI硬件开发工具生态热身赛`

**一句话定位**：通用 DRC 只查几何，Bmsdou 查"电气隐患"，而且不只给报告——它能
**自己改工程，改完拿官方工具复验**。以嘉立创 EDA CLI / `.eprj3` 为统一数据源：
确定性规则引擎判定 → LLM 做机理解释（不下结论）→ 纯文件级 ECO 写入器件级改版 →
`format validate` + 在线回读复验 → 出改前/改后 ECO 变更记录。

## 闭环实测（一条命令走完，2026-12-15 本机真实输出）

| 步骤 | 命令 | 结果 |
|---|---|---|
| ① 筛查 | `bmsdou review boards/bms-risk-board/ground-truth-manifest.json --out reports/bms-risk-board` | 31 条结论（高 15 / 中 15 / 低 1），17 风险簇 |
| ② 自动改版 | `bmsdou eco ... --project boards/bms-risk-board --out build/eco-risk-board --apply` | 3 条器件换型落盘（D1/F1/U5），清单外 25 条标 manual 人工 |
| ③ 官方格式复验 | 同上（内置 `lceda-pro format validate`） | **error=0**，warning/info 与原件完全一致 |
| ④ 在线回读复验 | 同上加 `--verify-online` | **改前 31 条 → 改后 28 条，高危 15 → 13，清零 3 条** |

```
$ python -m bmsdou eco boards/bms-risk-board/ground-truth-manifest.json \
    --project boards/bms-risk-board --out build/eco-risk-board --apply --verify-online
ECO 提案：3 条可落盘 / 0 条跳过（整改计划 28 条操作，其中自动 3 条）
  [F01] D1  Manufacturer Part：SMBJ54A → SMBJ16A（规则 bom.tvs_clamp）
  [F02] F1  Manufacturer Part：nSMD075-13.2V → nSMD075-33V（规则 bom.pptc_hold_voltage）
  [F03] U5  Manufacturer Part：TJA1050T/CM,118 → SN65HVD230DR（规则 bom.ic_supply_range）
格式复验：error=0（通过）
在线复验：改前 31 条（高 15）→ 改后 28 条（高 13），清零 3 条
```

**为什么这条路值钱**：不依赖桌面 GUI，评审环境 / CI 能复现；改的是工程副本，绝不覆盖
原件；改完既有官方格式校验、又有官方工具在线回读重跑规则的改前/改后对照；每一笔改动
都落 `eco-record.json / .md`（改了什么、依据哪条规则、哪些字段需人工同步）。
详见 [`docs/eco.md`](docs/eco.md)。

## 不是只有自建样板：第三方真实工程跑通

| 样本 | 来源 | 结果 |
|---|---|---|
| 555 呼吸灯 | 嘉立创 EDA 官方 CLI 练习教程 | 10 器件 / 7 网络 / 28 引脚，0 条结论，7 跑 / 20 跳 |
| **EthBridge_Hardware** | **GitHub `BaLuoBiYa/EthBridge_Hardware` @`54383f7`（GPL-3.0）EtherCAT 桥接板** | **79 器件 / 141 网络 / 253 引脚，0 条结论，7 跑 / 20 跳** |

第三方工程第一次跑就抓到一个真实缺陷：多页原理图跨页网表引用别页器件，规则层
`board.component()` 直接抛 `ParseFailure` 打断整板审查 → 已修（`Board.find_component`
判空跳过，涉及 6 个模块 12 处），回归测试 `tests/test_crosspage.py`。
详见 [`docs/generalization.md`](docs/generalization.md)。

## 目标验收表（预注册 · 2026-12-09 立项时写死，不许事后改口径）

| # | 立项目标 | 验收口径 | 状态 |
|---|---|---|---|
| 1 | 五大规则模块 | BOM 裕量 / 拓扑网表 / 高压隔离 / 布局 SI / 低功耗通路，各自可运行，规则 YAML 可配置 | ✅ 27 条规则 |
| 2 | 证据链反幻觉架构 | 每条风险结论携带证据对象（器件参数/网络名/坐标/数值）+ 复现命令；LLM 不下裸结论 | ✅ 规则层 + 多模型适配层 prompt 双重落实；`review` 默认接入模型，结论仍全来自规则引擎（`docs/multi-model.md`） |
| 3 | EDA 真实接入 | 全链路走真实 `lceda-pro` CLI + `.eprj3`，`format validate` 通过，无预设假结果 | ✅ 在线读板 + 真机回写 + 文件级 ECO 复验均跑通 |
| 4 | 可运行测试案例 | ≥3 个，含安装步骤 / 运行命令 / 预期结果 | ✅ 见 `docs/quickstart.md`（555 练习板 / 风险版 / 整改版 / **闭环 ECO**） |
| 5 | 风险版检出率 | ≥95%（ground-truth 埋点 ≥20，评测脚本核算） | ✅ 96.4%（27/28） |
| 6 | 误报率 | ≤10% | ✅ 0.0%（0/31） |
| 7 | 整改版清零率 | 100% | ✅ 100%（0 条结论） |
| 8 | 异常输入容错 | 全链路零崩溃，优雅报错（演示视频含此演示） | 🔶 代码层达标（173 例测试含异常路径 + 跨页鲁棒性）；演示视频待录 |
| 9 | 多模型兼容 | ≥5 家厂商同版本同套样例实测，见 `docs/multi-model.md` | 🔶 5 家适配框架 + 反幻觉 prompt + `review` 默认调用路径 + 一键实测脚本；真实实测待用户侧 API Key，不伪造 |
| 10 | 演示视频 | 使用场景 + 操作演示（含异常处理）+ 对照立项目标逐项核验 | ⬜ 脚本与分镜已备 |
| 11 | 连续提交 | 建仓起真实、连续 commit，无临近截止一次性上传 | 🔶 远程 18 个真实 commit 可见，持续提交中 |
| 12 | 泛化验证 | 选取第三方开源工程，全链路可跑通（立项承诺） | ✅ 第三方公开开源工程 1 个（EthBridge，GitHub，GPL-3.0）全链路跑通；立创开源广场工程下载需登录、未抓取（不冒名） |
| 13 | **闭环改版（阶段 6）** | 能改工程并用官方工具复验，出改前/改后对照 | ✅ 31 → 28，高危 15 → 13，`format validate` error=0，ECO 记录落盘 |

## 边界声明

只做静态图纸（原理图/PCB 数据）风险筛查与器件级 ECO 改版；**不替代**测试台实测、
热/EMC 仿真与安规认证；自动改版前逐项可预览、只改副本不覆盖原件；LCSC 供应商
编号等库元数据不编造，列为「需人工同步」由工程师在 EDA 内补全。

## 来源声明与合规

本仓库**全部代码为参赛期间新写**，不包含任何赛前项目代码（反"换壳"自查）；开源项目
（如 OpenAI Codex CLI，Apache-2.0）仅作设计参考，未复制其源码，详见 `THIRD-PARTY.md`。
第三方泛化样本（EthBridge，GPL-3.0）**不打包进仓库**，由 `tools/fetch_thirdparty.py`
按固定 commit 拉取，`thirdparty/` 已 gitignore。

## 快速开始

```bash
# 环境：Python 3.13+ / 嘉立创 EDA 专业版 4.1.126+（CLI 随客户端自带）
git clone <本仓库>
cd bmsdou

# ⚠️ 建 venv 锁解释器：默认 python 可能没装 PyYAML，会导致测试假挂
C:/Python314/python.exe -m venv .venv       # Windows；Linux/macOS 用 python3
.venv/Scripts/python -m pip install -r requirements.txt   # Linux/macOS: .venv/bin/python
set PYTHONPATH=src                          # PowerShell: $env:PYTHONPATH="src"
# 下面所有 python 命令均指 .venv 里的解释器

# 单测（标准库 unittest，一键全绿，173 例）
python run_tests.py

# 规则引擎加载期自测 / 双板指标评测
python -m bmsdou.rules.selftest
python -m bmsdou.evaluate

# ① 筛查（Agent 调度 → 规则判定 → 定位/聚簇 → 双格式报告）
python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --out reports/bms-risk-board

# ② 闭环改版：纯文件级 ECO（改副本 → 官方 format validate → 可选在线回读复验）
python -m bmsdou eco boards/bms-risk-board/ground-truth-manifest.json \
  --project boards/bms-risk-board --out build/eco-risk-board --apply --verify-online

# SARIF 2.1.0 输出（结论进 GitHub Code Scanning / VS Code 等通用工具链）
python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json \
  --out reports/bms-risk-board --sarif reports/bms-risk-board/report.sarif

# 单条规则证据回放（只打印，不覆盖整板报告）
python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule isolation.opto_common_ground

# ③ 第三方工程泛化验证（先拉取 GPL 样本，再跑全链路）
python tools/fetch_thirdparty.py
python tools/generalization_check.py --out docs/generalization-evidence.json

# 真机回写（需要桌面会话，可选）：先复制工程目录再回写
cp -r boards/bms-risk-board build/fixdemo
python -m bmsdou fix boards/bms-risk-board/ground-truth-manifest.json \
  --apply build/fixdemo/bms-risk-board.eprj3 --log reports/bms-risk-board/apply-log.json

# 工程豁免（可选）：默认读仓库根 waivers.yaml；--no-waivers 可全部忽略
python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --no-waivers

# 模型机理解释：配了任一厂商 API Key 就自动调用（--no-llm 关闭）；
# 未配 Key 时报告头如实写「模型解释：跳过（未检测到任何厂商 API Key）」
set DEEPSEEK_API_KEY=sk-xxx        # 也可用 DASHSCOPE_API_KEY / ZHIPU_API_KEY / MOONSHOT_API_KEY / ARK_API_KEY

# 报告快照：确认口径变更为预期后显式更新
python tools/update_snapshots.py
```

四个可运行案例（含安装、命令与预期输出）见 [`docs/quickstart.md`](docs/quickstart.md)。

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
    eco.md              阶段 6：纯文件级 ECO 闭环（改工程 → 复验 → 变更记录）
    waiver.md           工程豁免口径（责任人 / 到期日 / 安全关键拒绝）
    quickstart.md       四个可运行案例（安装 / 命令 / 预期输出）
    rules/              五大规则模块机理文档（阶段 3）
    RULE_INDEX.md       27 条规则权威清单（从 descriptor 自动生成，勿手改）
    multi-model.md      多模型接入与实测记录（review 默认路径 + 实测矩阵）
    generalization.md   泛化验证（第三方 EthBridge 工程 + 跨页缺陷修复记录）
    generalization-evidence.json  泛化验证结构化证据（可逐字段核对）
  boards/               .eprj3 演示工程：风险版 / 整改版 / 555 + ground-truth manifest
  thirdparty/           第三方样本拉取目录（gitignore，GPL-3.0，用 fetch 脚本获取）
  tools/eda/            阶段 1 建板工具：CLI 封装、原理图生成器、截图与自洽校验
  tools/gen_rule_docs.py       规则清单生成器（--check 校验是否最新）
  tools/probe_models.py        多模型一键实测矩阵（读环境变量 Key）
  tools/generalization_check.py 泛化验证（任意工程全链路 + 结构化证据）
  tools/fetch_thirdparty.py    第三方开源工程拉取（固定 commit，可复现）
  tools/update_snapshots.py    报告快照更新（仅在确认口径变更为预期时使用）
  waivers.example.yaml  工程豁免模板
  tests/snapshots/      双板报告规范化快照（防口径漂移）
  src/bmsdou/
    cli/                CLI 封装：版本握手 / 超时 / 降级上报 / 异常分类
    models.py           结构化数据模型（器件 / 网络 / 引脚 / 走线 / 图页）
    parser/             工程索引解析、manifest 基线解析、在线回读解析
    rules/              规则引擎：器件库 / 电路分析底座 / 证据模型 / 优先级链 / 五大模块
    rules/waiver.py     工程豁免：责任人 / 到期日 / 安全关键拒绝
    agent/              画像 / 调度 / 坐标定位 / 风险聚类 / 审查编排
    agent/llm.py        多模型适配层（OpenAI 兼容 + 反幻觉 prompt + 默认调用）
    report/             Markdown + JSON 双格式报告 + 溯源指纹 + 快照 + SARIF 2.1.0
    fix/                整改计划 / 干跑验证 / 真机回写与回读校验（含幂等跳过）
    eco.py              纯文件级 ECO：记录流改写 + 官方格式复验
    cli/main.py         命令行入口：review / fix / eco / doctor
    evaluate.py         双板指标评测脚本（检出率 / 误报率 / 清零率）
    errors.py           异常分类体系
  tests/                173 例单测（模型 / 索引 / manifest / CLI / 在线解析 / 规则引擎 / SARIF / 多模型 / 幂等 / ECO / 跨页鲁棒性 / 文档一致性 / 异常路径）
  requirements.txt      运行依赖（唯一第三方：PyYAML）
  run_tests.py          一键测试入口
  LICENSE / THIRD-PARTY.md
```

## 许可证

MIT，见 [LICENSE](LICENSE)。
