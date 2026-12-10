# 报告格式与证据链

> 阶段 4 ｜ 代码：`src/bmsdou/report/markdown.py` ｜ CLI：`python -m bmsdou review <board> --out DIR`

## 一次生成两份

| 文件 | 读者 | 用途 |
|---|---|---|
| `report.md` | 人 | 概览 → 按模块逐条 → 风险簇 → 调度日志附录 → 复现命令 |
| `report.json` | 机器 | 同内容的机读版，字段见下 |

## Markdown 结构

1. 标题 + 数据来源 + 生成时间 + 复算命令（一条命令能重跑出同一份报告）
2. **结论概览**：总条数、高/中/低分布、簇数、板级规模、调度统计、电源轨、分区分布
3. **结论明细**：按五大模块分组，每条含
   - 等级 + 一句话结论
   - 判定：为什么会这样判
   - 位置：分区（如 B2 区）+ 方位 + 首位号
   - 证据：`位号.引脚·网络·坐标(数值)`
   - 规则 ID + **单规则复现命令**
4. **风险簇**：同一处电路的多条结论合并，给簇编号与成员
5. **调度日志附录**：每条规则的 seq / 决策 / 理由（跳过必须给理由）
6. **复现命令**：整板与单规则两种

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
| `summary` | total / high / medium / low / clusters / highClusters |
| `board` | 名称、器件数、网络数、引脚数、图页尺寸 |
| `profile` | 器件类别直方图、标签、电源轨、独立地 |
| `findings[]` | ruleId / severity / module / title / detail / zone / evidences[] / command |
| `clusters[]` | id / severity / module / refs / nets / zones |
| `plan.steps[]` | seq / ruleId / decision / reason |

`evidences[]` 每项含 `ref / pin / net / x / y / value / note`，与 Markdown 证据行一一对应。

## 回放

```bash
# 整板
PYTHONPATH=src python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --out reports/bms-risk-board

# 单条规则（只打印、不覆盖整板报告）
PYTHONPATH=src python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule isolation.opto_common_ground
```

退出码：`0` 无高危；`2` 存在高危结论（便于 CI 挡门）。
