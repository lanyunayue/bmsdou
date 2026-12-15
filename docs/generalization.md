# 泛化验证（立项承诺兑现）

> 立项承诺原文："自建 BMS 继电器采集板风险版/整改版 .eprj3 双版本演示工程……
> 并选取立创开源广场开源工程做泛化验证——真实输入、真实输出、全程录屏留证。"
> 验收指标："泛化工程全链路可跑通。"

## 一句话结论

解析器**不对自建 BMS 样板过拟合**：对两块结构完全不同的第三方工程——555 呼吸灯
（10 器件/7 网络）与 EtherCAT 桥接板 EthBridge（**79 器件/141 网络/253 引脚，6 页原理图**）
——`打开 → 结构化解析 → 画像 → 调度 → 规则 → 定位/聚类 → 双格式报告`全链路跑通，
不适用的规则逐条写明跳过理由，且不硬凑 BMS 结论（两块板均为 0 条）。

## 泛化样本与来源（诚实标注，不伪造）

| 样本 | 来源 | 类型 | 链路 |
|---|---|---|---|
| `555-practice.manifest.json` | 嘉立创 EDA 官方 CLI 练习教程（555 呼吸灯），经 lceda-pro 在线回读固化 | 异质工程（非 BMS 自建板） | 离线解析 |
| `555-practice.eprj3` | 同上工程的原始工程文件 | 同上 | 真实 CLI 在线回读 |
| **`EthBridge_Hardware`（EthBridge.eprj3）** | **GitHub [BaLuoBiYa/EthBridge_Hardware](https://github.com/BaLuoBiYa/EthBridge_Hardware) @`54383f7`（GPL-3.0）** | **第三方真实开源硬件工程（EtherCAT 桥接板）** | **真实 CLI 在线回读** |

**关于"开源广场"的口径校正**：EthBridge 是 GitHub 上的公开开源硬件工程（有独立
许可证 GPL-3.0），**不是立创开源广场（oshwhub.com）的页面工程**——后者下载需账号
登录 + 积分，纯命令行无登录态拿不到。不把 GitHub 工程说成开源广场工程；如实记为
"第三方公开开源工程样本 1 个"，`thirdPartySampleCount = 1`。

**为什么 EthBridge 不打包进仓库**：它是 GPL-3.0 独立许可证，打包进来会把它的许可证
传染到本仓库的分发物。仓库改为固定 `repo + commit + 文件清单`，给一条命令拉取：

```bash
python tools/fetch_thirdparty.py          # 拉取 EthBridge_Hardware 到 thirdparty/（已 gitignore）
python tools/fetch_thirdparty.py --list   # 查看已登记样本
```

## 复现命令

```bash
python tools/fetch_thirdparty.py            # 1) 拉第三方样本（~12MB，幂等）
python tools/generalization_check.py \
  --out docs/generalization-evidence.json   # 2) 跑全部已登记样本，固化结构化证据
```

实测输出（2026-12-15）：

```
== 泛化样本：555-practice ==
   解析：10 器件 / 7 网络 / 28 引脚
   结论：0 条 ｜ 规则 7 跑 / 20 跳
   事实：{'opened': True, 'structuredParse': True, 'skipExplained': True, 'noForcedFindings': True}
== 泛化样本：555-practice-online ==
   解析：10 器件 / 7 网络 / 28 引脚
   结论：0 条 ｜ 规则 7 跑 / 20 跳
== 泛化样本：EthBridge_Hardware ==
   来源：GitHub BaLuoBiYa/EthBridge_Hardware @54383f7（GPL-3.0）EtherCAT 桥接板
   解析：79 器件 / 141 网络 / 253 引脚
   结论：0 条 ｜ 规则 7 跑 / 20 跳
   事实：{'opened': True, 'structuredParse': True, 'skipExplained': True, 'noForcedFindings': True}

全链路可跑通（至少一个异质样本）：是
其中第三方真实开源工程样本：1 个（已拉取并全链路跑通）
```

结构化证据（`docs/generalization-evidence.json`）记录每个样本的来源、器件/网络数、
结论数、跳过理由、输入 sha256、规则集 sha256，评审可逐字段核对。

## 泛化样本真的抓到了 bug（这是泛化的价值）

第一次跑 EthBridge 直接崩：

```
ParseFailure: [PARSE_FAILURE] 找不到器件 U21
  at rules/circuit.py:149 _series_led -> board.component(ref)
```

**根因**：多页原理图只回读单页时，网表里会出现**别页器件的位号**（U21 在别的页），
规则层遍历网表时假定"每个位号都在本页器件清单里"，`board.component()` 直接抛异常，
整板审查中断。555 练习板只有一页，永远暴露不了这个问题。

**修复**：`Board.find_component(ref)` 查不到返回 `None`；规则层所有"从网表遍历位号"
的入口（`circuit.py` 的电阻/LED/电容扫描、`bom.py`、`isolation.py`、`layout_si.py`、
`low_power.py`、`topology.py`）改为判空跳过而不是抛异常。
回归单测 `tests/test_crosspage.py`：往网表里注入不存在的器件 `U99`，断言不崩且不产出
假结论（风险板仍 31 条、练习板仍 0 条）。

## 为什么 0 结论也是泛化成功的证据

泛化验证要证明的不是"在别人板上也能报一堆风险"，而是"解析器在新工程上不崩、不瞎报"。
EthBridge 上 20 条规则按适用性跳过、7 条照跑且无结论——这恰恰证明：
1. 规则没有写死针对自建 BMS 板的位号/网络名；
2. 非 BMS 工程不会被硬套 BMS 风险（反幻觉）；
3. 每种跳过都有工程理由，可人工复核。

## 与反幻觉架构的一致性

泛化脚本只调用确定性规则引擎（同 `bmsdou review`），不使用 LLM 下结论；证据来自
`.eprj3` 结构化字段与规则判定，符合"每条结论带可复核证据链、LLM 不下裸结论"的架构红线。
