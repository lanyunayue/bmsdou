# 报告格式与证据链

> 阶段 4 ｜ 代码：`src/bmsdou/report/markdown.py` ｜ CLI：`python -m bmsdou review <board> --out DIR`

## 一次生成两份

| 文件 | 读者 | 用途 |
|---|---|---|
| `report.md` | 人 | 概览 → 按模块逐条 → 风险簇 → 调度日志附录 → 复现命令 |
| `report.json` | 机器 | 同内容的机读版，字段见下 |

## Markdown 结构

1. 标题 + 数据来源 + 生成时间 + **规则集指纹 / 输入指纹** + 复算命令
2. **结论概览**：总条数、高/中/低分布、簇数、板级规模、调度统计、电源轨、分区分布、
   豁免条数
3. **结论明细**：按五大模块分组，每条含
   - 等级 + 一句话结论（被豁免的标成 `[中·已豁免]`）
   - 判定：为什么会这样判
   - 位置：分区（如 B2 区）+ 方位 + 首位号
   - 证据：`位号.引脚·网络·坐标(数值)`
   - 规则 ID + **单规则复现命令**
4. **风险簇**：同一处电路的多条结论合并，给簇编号与成员
5. **调度日志附录**：每条规则的 seq / 决策 / 理由（跳过必须给理由）
6. **工程豁免与越权拦截**（有内容才出现）：生效豁免、被拒豁免及原因、过期提示
7. **复现命令**：整板与单规则两种

## 溯源块（自证）

报告头有两枚指纹，用来堵住"结论是不是后来调出来的"这种怀疑：

| 字段 | 含义 |
|---|---|
| `rulesetSha256` | 规则源码 + 器件库 `parts.yaml` + 阈值 `config.yaml` 的整体 sha256 |
| `inputSha256` | 被审查的那份数据文件（manifest / 工程）的 sha256 |

规则或器件库改一个字节，`rulesetSha256` 就变；输入换一份，`inputSha256` 就变。
两者与 `version`、`command` 一起写进 Markdown 头与 `report.json` 的 `provenance`。

**路径脱敏**：报告内出现的路径一律转成相对路径；仍是绝对路径时只保留末两段，
不外带盘符、用户名、构建机目录。这道纪律与交付物合规要求一致。


## 证据行格式

```
U4.2·网络 GND·坐标 (590, 480)
D1.2·网络 BAT+·坐标 (520, 300)·数值 14.6V
```

四要素缺一不可：**位号 + 引脚、网络名、坐标、数值（适用时）**。数值只挂在真正承受它的
那个引脚上（例如分压上臂只在母线脚标 14.6V），避免一处数值被复制到两只脚造成误读。

## JSON 字段

| 字段 | 说明 |
|---|---|
| `summary` | total / high / medium / low / waived / clusters / highClusters |
| `board` | 名称、器件数、网络数、引脚数、图页尺寸 |
| `profile` | 器件类别直方图、标签、电源轨、独立地 |
| `findings[]` | ruleId / severity / module / title / detail / zone / evidences[] / command / waiver |
| `clusters[]` | id / severity / module / refs / nets / zones |
| `plan.steps[]` | seq / ruleId / decision / reason |
| `waivers` | active / rejected / warnings |
| `provenance` | tool / version / rulesetSha256 / inputPath / inputSha256 / command |

`evidences[]` 每项含 `ref / pin / net / x / y / value / note`，与 Markdown 证据行一一对应。

## 回放

```bash
# 整板
PYTHONPATH=src python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --out reports/bms-risk-board

# 单条规则（只打印、不覆盖整板报告）
PYTHONPATH=src python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule isolation.opto_common_ground
```

退出码：`0` 无高危；`2` 存在高危结论（便于 CI 挡门）。

## 报告快照（防口径漂移）

双板报告的规范化结果存在 `tests/snapshots/`，由 `tests/test_snapshot.py` 逐字段比对：

- 规范化只删易变字段（`provenance` / `generatedAt`），其余一律参与比较；
- 有任何差异测试就红，不会静默通过；
- 确认是预期变更后，跑 `python tools/update_snapshots.py` 显式更新，并在 commit 里写原因。

这条纪律的用处很直接：规则等级、证据行、跳过理由被"顺手"改动时，快照会先叫出来，
指标还没变好看之前就拦住。
