# 纯文件级 ECO —— 改工程 → 复验 → 出变更记录（`bmsdou eco`）

> 阶段 6 落地。把"筛查工具"升级为"能自己改工程、改完拿官方工具复验的整改 Agent"。
> 全程**不需要桌面 GUI**，评审环境 / CI 可复现。

## 为什么不用 `fix --apply`

`fix --apply` 走 `lceda-pro` 桌面会话（`session open` → JS 调 API 替换器件），
在没装客户端的评审环境 / CI 里跑不了。而嘉立创专业版工程的原理图 `.esch2`
是**文本记录流**（JSON 记录用 `|` / `||` 分隔、行尾 CRLF），器件属性就是
`ATTR` 记录（`key=Manufacturer Part / Value / ...`），可以按记录原位改写。

## 一条命令跑闭环

```bash
set PYTHONPATH=src

# 1) 预览：只算提案，不写任何文件
python -m bmsdou eco boards/bms-risk-board/ground-truth-manifest.json \
  --project boards/bms-risk-board --out build/eco-risk-board

# 2) 落盘：复制工程到 --out，改副本（绝不覆盖原件），跑官方 format validate
python -m bmsdou eco boards/bms-risk-board/ground-truth-manifest.json \
  --project boards/bms-risk-board --out build/eco-risk-board --apply

# 3) 全闭环：改完后用 lceda-pro CLI 在线回读副本并重跑规则，出改前/改后对照
python -m bmsdou eco boards/bms-risk-board/ground-truth-manifest.json \
  --project boards/bms-risk-board --out build/eco-risk-board --apply --verify-online
```

本机实测（2026-12-15）：

```
ECO 提案：3 条可落盘 / 0 条跳过（整改计划 28 条操作，其中自动 3 条）
  [F01] D1  Manufacturer Part：SMBJ54A → SMBJ16A（规则 bom.tvs_clamp）
       需人工同步：Datasheet
  [F02] F1  Manufacturer Part：nSMD075-13.2V → nSMD075-33V（规则 bom.pptc_hold_voltage）
       需人工同步：Datasheet
  [F03] U5  Manufacturer Part：TJA1050T/CM,118 → SN65HVD230DR（规则 bom.ic_supply_range）
格式复验：error=0（通过）
在线复验：改前 31 条（高 15）→ 改后 28 条（高 13），清零 3 条
```

## 产物（都在 `--out` 目录里）

| 文件 | 内容 |
|---|---|
| `eco-record.json` | 机读：`applied`（改了什么）、`skipped`（没改/为什么）、`beforeSha256` / `afterSha256`、`validate`、`summary`（改前/改后条数、清零数） |
| `eco-record.md` | 人读：改前 vs 改后指标表 + 变更明细 + 每条的「需人工同步」字段 + 官方复验结果 |
| 改版后的工程副本 | `--out/*.eprj3` 及 `sch/`、`pcb/` —— 可直接用 EDA 打开或继续 `review` |

## 能力边界（诚实声明，不外推）

| 会做 | 不做 |
|---|---|
| 只改 `Manufacturer Part`（图面显示名 `={Manufacturer Part}` 就引用它） | 不编造 LCSC 供应商编号 / 零件名 / 描述 / 数据手册 —— 列为「需人工同步」，由工程师在 EDA 内重新检索器件后补全 |
| 实例级属性（只影响这一颗器件） | 不改符号 / 封装（`Device` uuid）——换型只在同类封装下成立，跨封装须回 EDA 重画 |
| 官方 `format validate` 复验格式合法 | 不保证电气/热/EMC 层面全部正确——那是测试台与仿真的职责 |
| 幂等：型号已是目标值、或当前值与计划不一致 → 记 skipped，不硬改 | 不做结构变更（加器件、改连线）——这些在整改计划里标 `manual` |

## 实现要点（给接手的人）

- `eco.scan_records()`：`json.JSONDecoder.raw_decode` 流式解析记录流，记录每条
  记录的 `[start, end)` 原文偏移；记录之间是 `|` / `||` 分隔，**不能**用
  `split("|")` 切（字符串值里可能含 `|`）。
- `eco.read_project_index()`：扫工程下所有 `.esch2`，产出
  `component_id -> {attrKey -> [Record]}` 与 `ref -> component_id`；`ref` 取自
  `ATTR(key=Designator)`。
- `eco.propose()`：只取整改计划里 `kind=replace_part and verified` 的自动操作；
  校验「器件在工程里找得到」「原理图当前型号与计划一致」「不是已经改过的幂等情形」。
- `eco.apply_edits()`：在记录文本里精确替换 `"value": "..."` 字面量，
  按偏移倒序拼回（只动被改记录的这几个字节）。
- 已知坑：改一个器件的 Value 类字段可能要联动改 4–6 处（`attributes` 块 +
  多条 `ATTR` 记录）；本模块只改实例 `Manufacturer Part` 一处（图面引用它），
  其它字段列进「需人工同步」，不做静默联动。
