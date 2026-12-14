# 工程豁免（waiver）

> 代码：`src/bmsdou/rules/waiver.py` ｜ 模板：`waivers.example.yaml` ｜ 单测：`tests/test_waiver.py`

## 为什么要有这一档

工程现场一定会说"这条我认了，别每次都报"。传统做法是关规则或删规则——结果就是
**规则集被现场慢慢掏空，指标看着漂亮，实际没人信**。成熟工具（如 KiCad 的 DRC
severity / exclusion 档位）走的是另一条路：把它变成一条可追溯的豁免记录，带责任人和到期日。

## 纪律边界（这四条是硬约束）

1. **必须指定位号**：只写规则 ID 等于关规则，直接拒绝。
2. **理由 / 责任人 / 到期日 缺一不可**：不接受"永久豁免"。
3. **高危结论与安全关键模块（`hv_isolation`）不允许豁免**，越权尝试一律拒绝并写进报告。
4. **被豁免的结论仍然出现在报告明细与统计里**，只加 `[已豁免]` 标注——不会凭空消失，
   指标也不会因为豁免变好看。

## 文件格式

```yaml
version: 1
waivers:
  - ruleId: layout.can_termination
    ref: R5
    reason: 已换 120Ω 1% 贴片件，实测 119.6Ω，图纸标注值待下一版刷新
    owner: 硬件组 / 张工
    expires: 2027-03-31
    ticket: RS035-112        # 可选
```

## 生效方式

```bash
# 默认读仓库根的 waivers.yaml（不存在视为空，不阻断）
python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --out reports/bms-risk-board

# 指定文件 / 临时全部忽略
python -m bmsdou review <board> --waivers path/to/waivers.yaml
python -m bmsdou review <board> --no-waivers
```

过期条目（`expires` 早于当天）一律按未豁免处理，并在报告第五章提示重新评估。

## 报告怎么呈现

- 概览里加一行"工程豁免 N 条"，并明确写"仍计入统计"；
- 明细里对应结论标成 `[中·已豁免]`，多一行 `- 豁免：理由 ｜ 责任人 ｜ 到期 ｜ 单号`；
- 第五章「工程豁免与越权拦截」列出：生效条目、被拒条目（含拒绝原因）、过期提示。

## 与指标口径的关系

`python -m bmsdou.evaluate` 的检出率 / 误报率 / 清零率**不看豁免**，因为豁免不删结论。
这是刻意的：豁免是给人看的工程动作，不是给指标用的橡皮擦。
