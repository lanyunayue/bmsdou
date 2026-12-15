# Bmsdou 规则清单（自动生成 · 请勿手改）

> 本表由 `python tools/gen_rule_docs.py` 从规则 descriptor 生成，是规则属性的单一事实源。
> 机理说明见 `docs/rules/` 五份文档；改规则后重跑生成器并提交，一致性由 `tests/test_rule_docs.py` 守护。

- 规则总数：**27** 条

## 高压隔离（`hv_isolation`）

| 规则 ID | 等级 | 安全关键 | 可自动整改 | 机理文档 |
|---|---|---|---|---|
| `isolation.comm_interface_uninsulated` | medium | 是 | 否 | [高压隔离.md](docs/rules/高压隔离.md) |
| `isolation.hv_divider_single_resistor` | medium | 是 | 否 | [高压隔离.md](docs/rules/高压隔离.md) |
| `isolation.opto_common_ground` | high | 是 | 否 | [高压隔离.md](docs/rules/高压隔离.md) |
| `isolation.relay_contact_domain` | medium | 是 | 否 | [高压隔离.md](docs/rules/高压隔离.md) |
| `isolation.shunt_common_ground` | high | 是 | 否 | [高压隔离.md](docs/rules/高压隔离.md) |

## BOM 裕量（`bom_margin`）

| 规则 ID | 等级 | 安全关键 | 可自动整改 | 机理文档 |
|---|---|---|---|---|
| `bom.cap_voltage_derating` | high | 否 | 否 | [BOM裕量.md](docs/rules/BOM裕量.md) |
| `bom.ic_supply_range` | high | 否 | 否 | [BOM裕量.md](docs/rules/BOM裕量.md) |
| `bom.pptc_hold_voltage` | medium | 否 | 否 | [BOM裕量.md](docs/rules/BOM裕量.md) |
| `bom.relay_coil_undervoltage` | high | 否 | 否 | [BOM裕量.md](docs/rules/BOM裕量.md) |
| `bom.resistor_power` | high | 否 | 否 | [BOM裕量.md](docs/rules/BOM裕量.md) |
| `bom.tvs_clamp` | high | 否 | 否 | [BOM裕量.md](docs/rules/BOM裕量.md) |

## 拓扑网表（`topology`）

| 规则 ID | 等级 | 安全关键 | 可自动整改 | 机理文档 |
|---|---|---|---|---|
| `topology.critical_pin_unconnected` | high | 否 | 否 | [拓扑网表.md](docs/rules/拓扑网表.md) |
| `topology.crystal_gnd_unconnected` | medium | 否 | 否 | [拓扑网表.md](docs/rules/拓扑网表.md) |
| `topology.driver_series_resistor` | medium | 否 | 否 | [拓扑网表.md](docs/rules/拓扑网表.md) |
| `topology.duplicate_ref` | high | 否 | 否 | [拓扑网表.md](docs/rules/拓扑网表.md) |
| `topology.single_pin_net` | medium | 否 | 否 | [拓扑网表.md](docs/rules/拓扑网表.md) |

## 布局 SI（`layout_si`）

| 规则 ID | 等级 | 安全关键 | 可自动整改 | 机理文档 |
|---|---|---|---|---|
| `layout.adc_rc_filter` | medium | 否 | 否 | [布局SI.md](docs/rules/布局SI.md) |
| `layout.can_termination` | medium | 否 | 否 | [布局SI.md](docs/rules/布局SI.md) |
| `layout.crystal_load_caps` | medium | 否 | 否 | [布局SI.md](docs/rules/布局SI.md) |
| `layout.diff_amp_missing` | medium | 否 | 否 | [布局SI.md](docs/rules/布局SI.md) |
| `layout.kelvin_missing` | high | 否 | 否 | [布局SI.md](docs/rules/布局SI.md) |

## 低功耗通路（`low_power`）

| 规则 ID | 等级 | 安全关键 | 可自动整改 | 机理文档 |
|---|---|---|---|---|
| `low_power.divider_always_on` | high | 否 | 否 | [低功耗通路.md](docs/rules/低功耗通路.md) |
| `low_power.ldo_dropout` | medium | 否 | 否 | [低功耗通路.md](docs/rules/低功耗通路.md) |
| `low_power.led_always_on` | medium | 否 | 否 | [低功耗通路.md](docs/rules/低功耗通路.md) |
| `low_power.opto_input_always_on` | medium | 否 | 否 | [低功耗通路.md](docs/rules/低功耗通路.md) |
| `low_power.relay_freewheel_missing` | high | 否 | 否 | [低功耗通路.md](docs/rules/低功耗通路.md) |
| `low_power.unused_opamp_channel` | low | 否 | 否 | [低功耗通路.md](docs/rules/低功耗通路.md) |

## 一致性契约

1. 每条规则必须有 `doc` 路径，且文件存在；
2. 五份机理文档「规则清单」表里的规则 ID 必须与本表逐条相等（无孤规则、无漏登记）；
3. 校验命令：`python -m unittest tests.test_rule_docs`。
