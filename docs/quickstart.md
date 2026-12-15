# 快速上手与三个测试案例

> 阶段 6 ｜ 环境：Windows + Python 3.13+ + 嘉立创 EDA 专业版 4.1.126+（HALF_OFFLINE）

## 安装

```bash
git clone https://github.com/lanyunayue/bmsdou.git
cd bmsdou
C:/Python314/python.exe -m venv .venv    # 建虚拟环境，锁住带 PyYAML 的解释器
.venv/Scripts/python -m pip install -r requirements.txt   # 只要 PyYAML
set PYTHONPATH=src                       # PowerShell: $env:PYTHONPATH="src"
.venv/Scripts/python -m bmsdou doctor    # 版本握手，connected: true
```

> ⚠️ 别直接用默认 `python`：若它没装 PyYAML，测试会假挂 16 项。统一用 `.venv` 里的解释器。

## 案例一：555 呼吸灯练习板（最小闭环 · 离线可复现）

```bash
python -m bmsdou review boards/555-practice/555-practice.manifest.json --out build/case1
```

> 用仓库内的结构化 manifest 而非 `.eprj3`，是为了让评审**无需安装 EDA 客户端、
> 无需 GUI 登录**即可复现（manifest 是 CLI 在线回读后固化的真实工程数据，非伪造）。
> 需要在线读板的场景见案例二之后「附：真机在线回读」。

预期输出：

```
板 555-practice：结论 0 条（高 0 / 中 0 / 低 0），风险簇 0 个；规则 7 跑 / 20 跳
```

读取 10 器件 / 7 网络 / 28 引脚；板上没有 BMS 特征，20 条规则按适用性跳过且逐条写明理由
（如「板上不存在 TVS / 自恢复保险丝 / 继电器，判定前提不成立」）。
这一条用来验「**跳过必须给理由**」与「无风险板不硬凑结论」，不是验检出率。退出码 0。

## 案例二：BMS 风险版（27 器件，28 条埋点）

```bash
python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --out reports/bms-risk-board
```

预期输出：

```
板 bms-risk-board：结论 31 条（高 15 / 中 15 / 低 1），风险簇 17 个；规则 27 跑 / 0 跳
```

与真实埋点比对：检出率 96.4%（27/28，B1 判为图纸不可判）、误报率 0.0%（0/31）。
退出码 2（存在高危）。

单条回放：

```bash
python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule isolation.opto_common_ground
```

## 案例三：BMS 整改版（52 器件，28 条整改）

```bash
python -m bmsdou review boards/bms-fixed-board/ground-truth-manifest.json --out reports/bms-fixed-board
```

预期输出：

```
板 bms-fixed-board：结论 0 条（高 0 / 中 0 / 低 0），风险簇 0 个；规则 26 跑 / 1 跳
```

清零率 100%：28 条整改全部生效，且没有把规则关掉充数（27 条规则里 26 条照跑）。

## 案例四：闭环改版 ECO（改工程 → 官方复验 → 改前/改后对照）

不需要桌面 GUI：直接改原理图记录流里的器件属性，写完立刻用官方 `format validate` 校验，
有 EDA 时再在线回读改后副本重跑规则。详见 [`eco.md`](eco.md)。

```bash
# 预览提案（不写文件）
python -m bmsdou eco boards/bms-risk-board/ground-truth-manifest.json \
  --project boards/bms-risk-board --out build/eco-risk-board

# 落盘 + 全闭环复验（改前 31 → 改后 28，清零 3，格式 error=0）
python -m bmsdou eco boards/bms-risk-board/ground-truth-manifest.json \
  --project boards/bms-risk-board --out build/eco-risk-board --apply --verify-online
```

预期输出（节选）：

```
ECO 提案：3 条可落盘 / 0 条跳过（整改计划 28 条操作，其中自动 3 条）
  [F01] D1  Manufacturer Part：SMBJ54A → SMBJ16A（规则 bom.tvs_clamp）
格式复验：error=0（通过）
在线复验：改前 31 条（高 15）→ 改后 28 条（高 13），清零 3 条
ECO 记录：build/eco-risk-board/eco-record.json / .md
```

## 附：整改计划与真机回写

```bash
# 只出计划（干跑验证，不动工程）
python -m bmsdou fix boards/bms-risk-board/ground-truth-manifest.json \
  --plan-out reports/bms-risk-board/fix-plan.json --plan-md reports/bms-risk-board/fix-plan.md

# 真机回写走桌面会话：先把整个工程目录复制一份（.eprj3 只是索引文件），在副本上跑
cp -r boards/bms-risk-board build/fixdemo
python -m bmsdou fix boards/bms-risk-board/ground-truth-manifest.json \
  --apply build/fixdemo/bms-risk-board.eprj3 --log reports/bms-risk-board/apply-log.json
```

预期：3 条自动项里 D1 换型成功并回读校验；F1、U5 因 EDA 符号几何校验被拒，自动降级人工，
拒绝原因逐条写进日志。退出码 3 表示有失败项（预期行为，不是崩溃）。
> 这条路依赖本机装了 lceda-pro；评审环境没有 EDA 时请走**案例四的 `eco`**（纯文件级，不需要 GUI）。

## 附二：报告自证与快照

每份报告头都带两枚指纹，任何人可以核对"这份结论是哪一版代码、对哪份数据跑出来的"：

```
> 规则集指纹：`sha256:7f814e179bcdf894` ｜ 输入指纹：`sha256:7227770a0c40b7b6`
```

规则源码、器件库、阈值配置改一个字节，规则集指纹就变。报告里的路径一律脱敏，
不外带盘符与本机目录。

口径若被改动，`python run_tests.py` 里的快照比对会先红：

```
python tools/update_snapshots.py    # 确认是预期变更后才跑，并在 commit 里写原因
```

## 附三：工程豁免

```bash
cp waivers.example.yaml waivers.yaml    # 按需填写，默认会被自动加载
python -m bmsdou review <board> --no-waivers   # 临时忽略全部豁免
```

高危结论与高压隔离模块**不接受豁免**，越权尝试会被拒绝并写进报告第五章；
被豁免的结论仍留在明细与统计里，只多一行责任人与到期日。详见 [`waiver.md`](waiver.md)。
