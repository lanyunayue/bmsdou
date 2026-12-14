# Bmsdou 设计风险前置筛查报告 · bms-risk-board

> 数据来源：ground-truth manifest（离线结构化数据）
> 生成时间：2026-12-14 12:20 ｜ 规则引擎：bmsdou 0.4.0
> 规则集指纹：`sha256:7f814e179bcdf894` ｜ 输入指纹：`sha256:7227770a0c40b7b6`
> 复算命令：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --out reports/bms-risk-board`

## 一、结论概览

这块板共 **31** 条结论：高危 15、中危 15、低危 1；按「同一处电路、多个后果」合并后为 **17** 个风险簇，其中高危簇 9 个。

- 板级规模：27 器件 / 19 网络 / 137 引脚 / 52 个 NC 标记
- 调度：27 条规则参与判定，0 条按适用性跳过（理由见附录）
- 电源轨：3V3 3.3V、BAT+ 14.6V、BAT_IN 14.6V、PACK+ 14.6V
- 分区分布：A1 区 3 条、A2 区 3 条、A3 区 2 条、B1 区 2 条、B2 区 9 条、B3 区 6 条、C2 区 2 条、C3 区 4 条

## 二、结论明细

### 高压隔离（5 条）

**1. [高] 光耦输入侧与输出侧共用同一地网络**

- 判定：U4 输入侧（2）与输出侧（3）都接在地网络上，隔离屏障被短接，光耦失去隔离意义。
- 位置：B2 区（中-中）·U4.2
- 证据：
  - U4.2·网络 GND·坐标 (590, 480)
  - U4.3·网络 GND·坐标 (680, 480)
- 规则：`isolation.opto_common_ground`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule isolation.opto_common_ground`

**2. [高] 采样分流电阻直接落在系统地上，高低压共地**

- 判定：Rs.2 为功率回流端却直接接系统地，高压回流与 MCU 地同属一个网络，未设独立采样地 / 单点星型接地。
- 位置：A2 区（左-中）·Rs.2
- 证据：
  - Rs.2·网络 GND·坐标 (320, 300)
  - U1.8·网络 GND·坐标 (775, 565)
- 规则：`isolation.shunt_common_ground`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule isolation.shunt_common_ground`

**3. [中] 对外接口地直连高压回流地**

- 判定：对外接口 J2 的地引脚（3）与高压回流共用同一系统地，通信接口未做隔离。
- 位置：A1 区（左-上）·J2.3
- 证据：
  - J2.3·网络 GND·坐标 (160, 195)
  - U5.2·网络 GND·坐标 (290, 195)
- 规则：`isolation.comm_interface_uninsulated`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule isolation.comm_interface_uninsulated`

**4. [中] 高压分压上臂由单颗电阻承担全部压降**

- 判定：R1 与 R2 组成分压，上臂只有 R1 一颗电阻，独自承受约 7.3V 压降；单颗贴片电阻的耐压与爬电距离覆盖不了高压域，应按规范串联多颗分压。
- 位置：B3 区（中-下）·R1.1
- 证据：
  - R1.1·网络 BAT+·坐标 (440, 650)·数值 14.6V
  - R1.2·网络 VSENSE·坐标 (480, 650)
- 规则：`isolation.hv_divider_single_resistor`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule isolation.hv_divider_single_resistor`

**5. [中] 继电器触点侧高压、线圈侧低压且共地**

- 判定：K1 触点（3,4）接高压网络，线圈却工作在 3.3V 低压域且与高压侧共地，未划分隔离区。
- 位置：C3 区（右-下）·K1.3
- 证据：
  - K1.3·网络 BAT+·坐标 (1010, 745)
  - K1.4·网络 PACK+·坐标 (1010, 695)
- 规则：`isolation.relay_contact_domain`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule isolation.relay_contact_domain`

### BOM 裕量（7 条）

**1. [高] 电容工作电压超过降额上限**

- 判定：C5（额定 16V）跨接在 BAT+/GND 之间，工作电压 14.6V 超过降额上限 12.8V（额定 16V × 0.8）。
- 位置：A2 区（左-中）·C5.1
- 证据：
  - C5.1·网络 BAT+·坐标 (280, 410)·数值 14.6V
  - C5.2·网络 GND·坐标 (320, 410)·数值 14.6V
- 规则：`bom.cap_voltage_derating`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule bom.cap_voltage_derating`

**2. [高] IC 供电电压超出数据手册范围**

- 判定：U5 推荐供电 4.75~5.25V，实际 3.3V（引脚 3）。
- 位置：A1 区（左-上）·U5.3
- 证据：
  - U5.3·网络 3V3·坐标 (290, 185)·数值 3.3V
- 规则：`bom.ic_supply_range`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule bom.ic_supply_range`

**3. [高] 继电器线圈供电低于吸合电压**

- 判定：K1 线圈额定 5V，实际供电 3.3V，低于吸合电压 3.8V（75% 额定）。
- 位置：C3 区（右-下）·K1.1
- 证据：
  - K1.1·网络 3V3·坐标 (1090, 695)·数值 3.3V
  - K1.2·网络 COIL-·坐标 (1090, 745)·数值 3.3V
- 规则：`bom.relay_coil_undervoltage`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule bom.relay_coil_undervoltage`

**4. [高] 电阻功耗超过额定降额线**

- 判定：串联支路 R8 电流 12.60mA，R8 159mW/100mW(159%)；降额线 50%。
- 位置：B3 区（中-下）·R8.1
- 证据：
  - R8.1·网络 BAT+·坐标 (440, 730)
  - R8.2·网络 LED_A·坐标 (480, 730)
- 规则：`bom.resistor_power`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule bom.resistor_power`

**5. [高] TVS 钳位电压远高于系统工作电压**

- 判定：D1 关断电压 54V，保护对象最高工作电压 14.6V，比值 3.7 超过 1.5，过压时钳位点远高于系统耐压。
- 位置：A3 区（左-下）·D1.1
- 证据：
  - D1.1·网络 GND·坐标 (280, 650)·数值 54V
  - D1.2·网络 BAT+·坐标 (320, 650)·数值 54V
- 规则：`bom.tvs_clamp`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule bom.tvs_clamp`

**6. [中] PPTC 保持电压低于系统最高工作电压**

- 判定：F1 保持电压 13.2V，低于电池满充 14.6V，正常充电即可能误动作。
- 位置：A3 区（左-下）·F1.1
- 证据：
  - F1.1·网络 BAT_IN·坐标 (265, 725)·数值 13.2V
  - F1.2·网络 BAT+·坐标 (335, 725)·数值 13.2V
- 规则：`bom.pptc_hold_voltage`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule bom.pptc_hold_voltage`

**7. [中] 电阻功耗超过额定降额线**

- 判定：串联支路 R1+R2 电流 7.30mA，R1 53mW/100mW(53%)，R2 53mW/100mW(53%)；降额线 50%。
- 位置：B3 区（中-下）·R1.1
- 证据：
  - R1.1·网络 BAT+·坐标 (440, 650)
  - R1.2·网络 VSENSE·坐标 (480, 650)
  - R2.1·网络 VSENSE·坐标 (440, 570)
  - R2.2·网络 GND·坐标 (480, 570)
- 规则：`bom.resistor_power`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule bom.resistor_power`

### 拓扑网表（8 条）

**1. [高] 关键引脚未连接**

- 判定：U5（ic）的 VREF 引脚 5 未接任何网络，参考电压引脚 未处理，工作状态不确定。
- 位置：B1 区（中-上）·U5.5
- 证据：
  - U5.5·坐标 (390, 175)·数值 引脚名 VREF
- 规则：`topology.critical_pin_unconnected`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule topology.critical_pin_unconnected`

**2. [高] 关键引脚未连接**

- 判定：U5（ic）的 S 引脚 8 未接任何网络，工作模式选择引脚 未处理，工作状态不确定。
- 位置：B1 区（中-上）·U5.8
- 证据：
  - U5.8·坐标 (390, 205)·数值 引脚名 S
- 规则：`topology.critical_pin_unconnected`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule topology.critical_pin_unconnected`

**3. [高] 关键引脚未连接**

- 判定：U1（mcu）的 NRST 引脚 7 未接任何网络，复位引脚 未处理，工作状态不确定。
- 位置：B3 区（中-下）·U1.7
- 证据：
  - U1.7·坐标 (775, 575)·数值 引脚名 NRST
- 规则：`topology.critical_pin_unconnected`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule topology.critical_pin_unconnected`

**4. [高] 关键引脚未连接**

- 判定：U1（mcu）的 BOOT0 引脚 44 未接任何网络，启动配置引脚 未处理，工作状态不确定。
- 位置：C3 区（右-下）·U1.44
- 证据：
  - U1.44·坐标 (945, 595)·数值 引脚名 BOOT0
- 规则：`topology.critical_pin_unconnected`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule topology.critical_pin_unconnected`

**5. [高] 关键引脚未连接**

- 判定：U6（driver）的 COM 引脚 9 未接任何网络，内部钳位二极管公共端 未处理，工作状态不确定。
- 位置：C2 区（右-中）·U6.9
- 证据：
  - U6.9·坐标 (1090, 295)·数值 引脚名 COM
- 规则：`topology.critical_pin_unconnected`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule topology.critical_pin_unconnected`

**6. [中] 晶振接地引脚未接地**

- 判定：Y1（晶振）的 2 脚未接地，外壳屏蔽与回流路径缺失。
- 位置：B2 区（中-中）·Y1.2
- 证据：
  - Y1.2·坐标 (490, 280)·数值 引脚名 GND
- 规则：`topology.crystal_gnd_unconnected`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule topology.crystal_gnd_unconnected`

**7. [中] 晶振接地引脚未接地**

- 判定：Y1（晶振）的 4 脚未接地，外壳屏蔽与回流路径缺失。
- 位置：B2 区（中-中）·Y1.4
- 证据：
  - Y1.4·坐标 (430, 300)·数值 引脚名 GND
- 规则：`topology.crystal_gnd_unconnected`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule topology.crystal_gnd_unconnected`

**8. [中] MCU 直驱负载输入且无串阻**

- 判定：U1.29 直接连到 U6.1（网络 DRV），中间无串联限流电阻，异常时易拉伤 IO。
- 位置：C2 区（右-中）·U1.29
- 证据：
  - U1.29·网络 DRV·坐标 (945, 445)
  - U6.1·网络 DRV·坐标 (1010, 365)
- 规则：`topology.driver_series_resistor`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule topology.driver_series_resistor`

### 布局 SI（5 条）

**1. [高] 电流采样取自功率网络，未做四线开尔文**

- 判定：Rs 为两端分流电阻，采样输入（U3.2、U3.3）直接取在功率网络上，功率电流与采样电流共用同一段铜箔，采样精度受走线电阻污染。
- 位置：A2 区（左-中）·Rs.1
- 证据：
  - Rs.1·网络 BAT-·坐标 (280, 300)
  - Rs.2·网络 GND·坐标 (320, 300)
  - U3.2·网络 BAT-·坐标 (580, 295)
  - U3.3·网络 GND·坐标 (580, 285)
- 规则：`layout.kelvin_missing`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule layout.kelvin_missing`

**2. [中] ADC 输入缺少 RC 低通**

- 判定：分压中点 VSENSE（R1+R2）直接进 U1.10（PA0-WKUP），既无串联电阻也无对地电容，采样线直接暴露在开关噪声下。
- 位置：B2 区（中-中）·U1.10
- 证据：
  - U1.10·网络 VSENSE·坐标 (775, 545)
  - R2.1·网络 VSENSE·坐标 (440, 570)
- 规则：`layout.adc_rc_filter`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule layout.adc_rc_filter`

**3. [中] CAN 终端电阻偏离标准值**

- 判定：R5 跨接在 CANH/CANL 作终端电阻，取值 100Ω，偏离标准 120Ω（容差 5%）。
- 位置：A1 区（左-上）·R5.1
- 证据：
  - R5.1·网络 CANH·坐标 (320, 120)·数值 100Ω
  - R5.2·网络 CANL·坐标 (360, 120)·数值 100Ω
- 规则：`layout.can_termination`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule layout.can_termination`

**4. [中] 晶振负载电容不成对**

- 判定：Y1 两端可用负载电容 1 颗，少于所需 2 颗，起振与频率不可控。
- 位置：B2 区（中-中）·Y1.1
- 证据：
  - Y1.1·网络 OSCIN·坐标 (430, 280)
  - Y1.3·网络 OSCOUT·坐标 (490, 300)
- 规则：`layout.crystal_load_caps`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule layout.crystal_load_caps`

**5. [中] 运放输入直接跨接分流电阻，缺差分放大网络**

- 判定：运放输入（U3.2、U3.3）直接跨在 Rs 两端，中间无串阻与匹配网络，共模电压直接进入输入端，无共模抑制能力。
- 位置：B2 区（中-中）·U3.2
- 证据：
  - U3.2·网络 BAT-·坐标 (580, 295)·数值 输入直连功率端
  - U3.3·网络 GND·坐标 (580, 285)·数值 输入直连功率端
- 规则：`layout.diff_amp_missing`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule layout.diff_amp_missing`

### 低功耗通路（6 条）

**1. [高] 电阻分压支路常接电源，休眠无法关断**

- 判定：R1+R2 串联支路直接从 14.6V 经纯电阻到地，静态电流 7.30mA，全程无开关器件，休眠期持续耗电。
- 位置：B3 区（中-下）·R1.1
- 证据：
  - R1.1·网络 BAT+·坐标 (440, 650)·数值 14.6V
  - R2.2·网络 GND·坐标 (480, 570)·数值 7.3mA
- 规则：`low_power.divider_always_on`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule low_power.divider_always_on`

**2. [高] 感性负载缺少续流路径**

- 判定：K1 线圈两端无并联续流二极管，驱动 U6 的 COM 钳位端（9）也未连接，关断瞬间反电动势无处泄放。
- 位置：C3 区（右-下）·K1.2
- 证据：
  - K1.2·网络 COIL-·坐标 (1090, 745)
  - U6.9·坐标 (1090, 295)
- 规则：`low_power.relay_freewheel_missing`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule low_power.relay_freewheel_missing`

**3. [中] 线性稳压压降过大、效率过低**

- 判定：U2 从 14.6V 线性降到 3.3V，压降 11.3V，效率约 23%，多余功率全部转为热量，休眠期仍持续损耗。
- 位置：B2 区（中-中）·U2.3
- 证据：
  - U2.3·网络 BAT+·坐标 (415, 380)·数值 14.6V
  - U2.4·网络 3V3·坐标 (505, 390)·数值 3.3V
- 规则：`low_power.ldo_dropout`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule low_power.ldo_dropout`

**4. [中] 指示灯经限流电阻直挂电源母线**

- 判定：D3 经 R8 直接挂在 BAT+ 上，无 MCU 或开关控制，待机时常亮耗电。
- 位置：B3 区（中-下）·R8.1
- 证据：
  - R8.1·网络 BAT+·坐标 (440, 730)
  - D3.2·网络 GND·坐标 (600, 730)
- 规则：`low_power.led_always_on`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule low_power.led_always_on`

**5. [中] 光耦输入侧经电阻直挂电源，阴极常接地**

- 判定：U4 输入侧经 R6 直接取自 BAT+，阴极直接接地，无开关控制，输入侧常通耗电。
- 位置：B2 区（中-中）·R6.1
- 证据：
  - R6.1·网络 BAT+·坐标 (440, 490)
  - U4.2·网络 GND·坐标 (590, 480)
- 规则：`low_power.opto_input_always_on`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule low_power.opto_input_always_on`

**6. [低] 未用运放通道未端接**

- 判定：U3 的第 2 通道（引脚 5,6,7）三端全部悬空，输入偏置不确定，静态电流持续消耗。
- 位置：B2 区（中-中）·U3.5
- 证据：
  - U3.5·坐标 (680, 275)
  - U3.6·坐标 (680, 285)
  - U3.7·坐标 (680, 295)
- 规则：`low_power.unused_opamp_channel`
- 复现：`python -m bmsdou review boards/bms-risk-board/ground-truth-manifest.json --rule low_power.unused_opamp_channel`

## 三、风险簇（同一处电路的多个后果）

- **R01 [高] 电容耐压裕量不足 等 5 项** — 位号 C5、D1、F1、R1、R2、R8；分区 A2、A3、B3；涉及规则 `bom.cap_voltage_derating`、`bom.resistor_power`、`bom.tvs_clamp`、`bom.pptc_hold_voltage`、`bom.resistor_power`
- **R02 [高] IC 供电电压低于额定范围 等 2 项** — 位号 K1、U5；分区 A1、C3；涉及规则 `bom.ic_supply_range`、`bom.relay_coil_undervoltage`
- **R03 [高] 光耦两侧共地 等 3 项** — 位号 J2、Rs、U1、U4、U5；分区 A1、A2、B2；涉及规则 `isolation.opto_common_ground`、`isolation.shunt_common_ground`、`isolation.comm_interface_uninsulated`
- **R04 [高] 分流电阻未采用开尔文连接 等 2 项** — 位号 Rs、U3；分区 A2、B2；涉及规则 `layout.kelvin_missing`、`layout.diff_amp_missing`
- **R05 [高] 分压采样通路无关断开关 等 3 项** — 位号 D3、R1、R2、R6、R8、U4；分区 B2、B3；涉及规则 `low_power.divider_always_on`、`low_power.led_always_on`、`low_power.opto_input_always_on`
- **R06 [高] 继电器线圈反电动势无泄放路径** — 位号 K1、U6；分区 C3；涉及规则 `low_power.relay_freewheel_missing`
- **R07 [高] 关键控制引脚悬空 等 2 项** — 位号 U5；分区 B1；涉及规则 `topology.critical_pin_unconnected`、`topology.critical_pin_unconnected`
- **R08 [高] 关键控制引脚悬空 等 2 项** — 位号 U1；分区 B3、C3；涉及规则 `topology.critical_pin_unconnected`、`topology.critical_pin_unconnected`
- **R09 [高] 关键控制引脚悬空** — 位号 U6；分区 C2；涉及规则 `topology.critical_pin_unconnected`
- **R10 [中] 高压采样分压上臂未串联 等 2 项** — 位号 K1、R1；分区 B3、C3；涉及规则 `isolation.hv_divider_single_resistor`、`isolation.relay_contact_domain`
- **R11 [中] ADC 采样线无 RC 滤波** — 位号 R2、U1；分区 B2；涉及规则 `layout.adc_rc_filter`
- **R12 [中] CAN 终端电阻取值错误** — 位号 R5；分区 A1；涉及规则 `layout.can_termination`
- **R13 [中] 晶振负载电容缺失** — 位号 Y1；分区 B2；涉及规则 `layout.crystal_load_caps`
- **R14 [中] LDO 压降过大** — 位号 U2；分区 B2；涉及规则 `low_power.ldo_dropout`
- **R15 [中] 晶振外壳地未接 等 2 项** — 位号 Y1；分区 B2；涉及规则 `topology.crystal_gnd_unconnected`、`topology.crystal_gnd_unconnected`
- **R16 [中] 驱动输入缺限流电阻** — 位号 U1、U6；分区 C2；涉及规则 `topology.driver_series_resistor`
- **R17 [低] 未用运放通道输入悬空** — 位号 U3；分区 B2；涉及规则 `low_power.unused_opamp_channel`

## 四、调度日志（附录）

规则按适用性筛选后执行；跳过必须写明理由，未登记适用条件的规则一律照跑。

```
01 RUN  bom.cap_voltage_derating                   high   板上具备电容，判定前提成立
02 RUN  bom.resistor_power                         high   板上具备电阻，判定前提成立
03 RUN  bom.tvs_clamp                              high   板上具备TVS，判定前提成立
04 RUN  bom.pptc_hold_voltage                      medium 板上具备自恢复保险丝，判定前提成立
05 RUN  bom.relay_coil_undervoltage                high   板上具备继电器，判定前提成立
06 RUN  bom.ic_supply_range                        high   板上具备集成电路，判定前提成立
07 RUN  topology.critical_pin_unconnected          high   板上具备MCU，判定前提成立
08 RUN  topology.crystal_gnd_unconnected           medium 板上具备晶振，判定前提成立
09 RUN  topology.driver_series_resistor            medium 板上具备驱动器、MCU，判定前提成立
10 RUN  topology.single_pin_net                    medium 无条件适用规则
11 RUN  topology.duplicate_ref                     high   无条件适用规则
12 RUN  isolation.opto_common_ground               high   板上具备光耦，判定前提成立
13 RUN  isolation.shunt_common_ground              high   板上具备分流电阻，判定前提成立
14 RUN  isolation.relay_contact_domain             medium 板上具备继电器、高压域，判定前提成立
15 RUN  isolation.comm_interface_uninsulated       medium 板上具备连接器、分流电阻，判定前提成立
16 RUN  isolation.hv_divider_single_resistor       medium 板上具备高压域、电阻，判定前提成立
17 RUN  layout.kelvin_missing                      high   板上具备分流电阻，判定前提成立
18 RUN  layout.diff_amp_missing                    medium 板上具备分流电阻、运放，判定前提成立
19 RUN  layout.can_termination                     medium 板上具备CAN 总线，判定前提成立
20 RUN  layout.crystal_load_caps                   medium 板上具备晶振，判定前提成立
21 RUN  layout.adc_rc_filter                       medium 板上具备MCU，判定前提成立
22 RUN  low_power.divider_always_on                high   板上具备电阻，判定前提成立
23 RUN  low_power.led_always_on                    medium 板上具备指示灯，判定前提成立
24 RUN  low_power.opto_input_always_on             medium 板上具备光耦，判定前提成立
25 RUN  low_power.relay_freewheel_missing          high   板上具备继电器，判定前提成立
26 RUN  low_power.ldo_dropout                      medium 板上具备线性稳压，判定前提成立
27 RUN  low_power.unused_opamp_channel             low    板上具备运放，判定前提成立
```

---

本报告只做静态图纸筛查，不替代测试台实测、热/EMC 仿真与安规认证；整改建议须由工程师确认后执行。