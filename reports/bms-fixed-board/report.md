# Bmsdou 设计风险前置筛查报告 · bms-fixed-board

> 数据来源：ground-truth manifest（离线结构化数据）
> 生成时间：2026-12-14 12:20 ｜ 规则引擎：bmsdou 0.4.0
> 规则集指纹：`sha256:7f814e179bcdf894` ｜ 输入指纹：`sha256:ab850928f87ace60`
> 复算命令：`python -m bmsdou review boards/bms-fixed-board/ground-truth-manifest.json --out reports/bms-fixed-board`

## 一、结论概览

这块板共 **0** 条结论：高危 0、中危 0、低危 0；按「同一处电路、多个后果」合并后为 **0** 个风险簇，其中高危簇 0 个。

- 板级规模：52 器件 / 40 网络 / 193 引脚 / 40 个 NC 标记
- 调度：26 条规则参与判定，1 条按适用性跳过（理由见附录）
- 电源轨：3V3 3.3V、BAT+ 14.6V、BAT_IN 14.6V、PACK+ 14.6V
- 独立地：SHUNT_GND

## 二、结论明细

本次筛查未发现规则可判定的风险。

## 三、风险簇（同一处电路的多个后果）

无。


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
26 SKIP low_power.ldo_dropout                      medium 板上不存在线性稳压，判定前提不成立
27 RUN  low_power.unused_opamp_channel             low    板上具备运放，判定前提成立
```

---

本报告只做静态图纸筛查，不替代测试台实测、热/EMC 仿真与安规认证；整改建议须由工程师确认后执行。