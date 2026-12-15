# -*- coding: utf-8 -*-
"""高压隔离规则（阶段 3R，安全关键，不可被配置关闭 / 降级）。

判定口径：高压域与低压域之间是否还存在实实在在的隔离屏障。
  * 隔离器件的两侧地是否被同一个系统地短接；
  * 采样分流电阻是否直接落在系统地上（等同高低压共地）；
  * 继电器触点侧（高压）与线圈侧（低压）是否共用同一接地域；
  * 对外通信接口的地是否与高压回流共用系统地上。
"""
from __future__ import annotations

from typing import Any

from ..circuit import (
    is_ground, is_hv_net, is_system_ground, pin_net, pin_nets, rail_voltage,
)
from ..evidence import Evidence
from ..finding import Finding
from ..registry import RuleContext, RuleDescriptor, RuleSpec

OPTO_INPUT_PINS = ("AN", "CAT")
OPTO_OUTPUT_PINS = ("EM", "COL")


def _system_ground_shunts(board: Any, ctx: RuleContext) -> list[tuple[str, str]]:
    """功率回流脚直接落在系统地上的分流电阻：(位号, 引脚号)。"""
    out: list[tuple[str, str]] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "shunt":
            continue
        sense = set(str(p) for p in (ctx.lib.get(comp.device_name, "sense_pins") or []))
        for num, net in pin_nets(board, comp.ref).items():
            if num in sense or not net:
                continue
            if is_system_ground(net):
                out.append((comp.ref, num))
    return out


def _mcu_ground_pin(board: Any, ctx: RuleContext) -> tuple[str, str]:
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "mcu":
            continue
        for num, pin in comp.pins.items():
            name = (pin.name or "").upper()
            if name.startswith("VSS") or name in ("GND", "AGND"):
                if is_ground(pin_net(board, comp.ref, num)):
                    return comp.ref, num
    return "", ""


def _opto_common_ground(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "optocoupler":
            continue
        in_side: list[str] = []
        out_side: list[str] = []
        for num, pin in comp.pins.items():
            name = (pin.name or "").upper()
            if name in OPTO_INPUT_PINS and is_ground(pin_net(board, comp.ref, num)):
                in_side.append(num)
            if name in OPTO_OUTPUT_PINS and is_ground(pin_net(board, comp.ref, num)):
                out_side.append(num)
        if not in_side or not out_side:
            continue
        findings.append(Finding(
            rule_id="isolation.opto_common_ground",
            module="hv_isolation",
            type="光耦两侧共地",
            title="光耦输入侧与输出侧共用同一地网络",
            message="%s 输入侧（%s）与输出侧（%s）都接在地网络上，隔离屏障被短接，"
                    "光耦失去隔离意义。" % (comp.ref, ",".join(in_side), ",".join(out_side)),
            severity="high",
            evidences=[Evidence.from_pin(board, comp.ref, num, command=ctx.command)
                       for num in in_side + out_side],
        ))
    return findings


def _shunt_common_ground(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    shunts = _system_ground_shunts(board, ctx)
    if not shunts:
        return findings
    mcu_ref, mcu_pin = _mcu_ground_pin(board, ctx)
    for ref, num in shunts:
        evidences = [Evidence.from_pin(board, ref, num, command=ctx.command)]
        if mcu_ref:
            evidences.append(Evidence.from_pin(board, mcu_ref, mcu_pin,
                                               command=ctx.command))
        findings.append(Finding(
            rule_id="isolation.shunt_common_ground",
            module="hv_isolation",
            type="高压侧与低压侧共地",
            title="采样分流电阻直接落在系统地上，高低压共地",
            message="%s.%s 为功率回流端却直接接系统地，高压回流与 MCU 地同属一个网络，"
                    "未设独立采样地 / 单点星型接地。" % (ref, num),
            severity="high",
            evidences=evidences,
        ))
    return findings


def _relay_contact_domain(board: Any, ctx: RuleContext) -> list[Finding]:
    hv_limit = float(ctx.threshold("hv_threshold_v", 12.0))
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "relay":
            continue
        contact_pins = [str(p) for p in
                        (ctx.lib.get(comp.device_name, "contact_pins") or [])]
        coil_pins = [str(p) for p in
                     (ctx.lib.get(comp.device_name, "coil_pins") or [])]
        contact_hv = [num for num in contact_pins
                      if is_hv_net(pin_net(board, comp.ref, num))]
        coil_v = [rail_voltage(pin_net(board, comp.ref, num), ctx)
                  for num in coil_pins]
        coil_known = [v for v in coil_v if v is not None]
        if not contact_hv or not coil_known:
            continue
        # 触点侧已是高压，线圈侧却接在低压域（< 高压门槛）→ 无隔离区
        if max(coil_known) >= hv_limit:
            continue
        findings.append(Finding(
            rule_id="isolation.relay_contact_domain",
            module="hv_isolation",
            type="继电器触点与低压网络无隔离区",
            title="继电器触点侧高压、线圈侧低压且共地",
            message="%s 触点（%s）接高压网络，线圈却工作在 %.1fV 低压域且与高压侧共地，"
                    "未划分隔离区。"
                    % (comp.ref, ",".join(contact_hv), max(coil_known)),
            severity="medium",
            evidences=[Evidence.from_pin(board, comp.ref, num, command=ctx.command)
                       for num in contact_hv],
        ))
    return findings


def _comm_interface_uninsulated(board: Any, ctx: RuleContext) -> list[Finding]:
    shunts = _system_ground_shunts(board, ctx)
    if not shunts:
        return []
    trx_pin = ("", "")
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "ic":
            continue
        names = {(pin.name or "").upper() for pin in comp.pins.values()}
        if not {"CANH", "CANL"} & names:
            continue
        for num, pin in comp.pins.items():
            if (pin.name or "").upper() in ("GND", "VSS") and is_ground(
                    pin_net(board, comp.ref, num)):
                trx_pin = (comp.ref, num)
                break
        if trx_pin[0]:
            break

    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "connector":
            continue
        for num, pin in comp.pins.items():
            if not is_ground(pin_net(board, comp.ref, num)):
                continue
            evidences = [Evidence.from_pin(board, comp.ref, num, command=ctx.command)]
            if trx_pin[0]:
                evidences.append(Evidence.from_pin(board, trx_pin[0], trx_pin[1],
                                                   command=ctx.command))
            findings.append(Finding(
                rule_id="isolation.comm_interface_uninsulated",
                module="hv_isolation",
                type="通信接口未隔离",
                title="对外接口地直连高压回流地",
                message="对外接口 %s 的地引脚（%s）与高压回流共用同一系统地，"
                        "通信接口未做隔离。" % (comp.ref, num),
                severity="medium",
                evidences=evidences,
            ))
    return findings


def _hv_divider_single_resistor(board: Any, ctx: RuleContext) -> list[Finding]:
    """高压采样分压上臂只由一颗电阻承担全部压降 → 耐压 / 爬电余量不足。"""
    hv = float(ctx.threshold("hv_threshold_v", 12.0))
    findings: list[Finding] = []
    for net in board.nets:
        legs: list[tuple[str, str]] = []  # (位号, 另一端网络)
        for ref, _ in [(p.ref, p.num) for p in net.pins]:
            comp = board.find_component(ref)
            if comp is None:          # 跨页器件不在本页器件清单里，跳过
                continue
            if ctx.lib.class_of(comp.device_name, ref) != "resistor":
                continue
            others = [n for n in pin_nets(board, ref).values() if n and n != net.name]
            legs.append((ref, others[0] if others else ""))
        if len(legs) != 2:
            continue
        (up_ref, up_net), (low_ref, low_net) = legs
        if not is_ground(low_net):
            up_ref, up_net, low_ref, low_net = low_ref, low_net, up_ref, up_net
        if not is_ground(low_net):
            continue
        rail = rail_voltage(up_net, ctx)
        if rail is None or rail < hv:
            continue
        up_pin = next((num for num, net in pin_nets(board, up_ref).items()
                       if net == up_net), "")
        r_up = float(ctx.lib.get(board.component(up_ref).device_name,
                                 "resistance", 0.0) or 0.0)
        r_low = float(ctx.lib.get(board.component(low_ref).device_name,
                                  "resistance", 0.0) or 0.0)
        drop = rail * r_up / (r_up + r_low) if (r_up + r_low) > 0 else rail
        findings.append(Finding(
            rule_id="isolation.hv_divider_single_resistor",
            module="hv_isolation",
            type="高压采样分压上臂未串联",
            title="高压分压上臂由单颗电阻承担全部压降",
            message="%s 与 %s 组成分压，上臂只有 %s 一颗电阻，独自承受约 %.1fV 压降；"
                    "单颗贴片电阻的耐压与爬电距离覆盖不了高压域，应按规范串联多颗分压。"
                    % (up_ref, low_ref, up_ref, drop),
            severity="medium",
            evidences=[Evidence.from_pin(board, up_ref, num,
                                         value="%.1fV" % rail if num == up_pin else "",
                                         command=ctx.command)
                       for num in board.component(up_ref).pins],
        ))
    return findings


def descriptors() -> list[RuleDescriptor]:
    return [
        RuleDescriptor(RuleSpec("isolation.opto_common_ground", "hv_isolation",
                                "光耦两侧共地核对", "high", safety_critical=True),
                       _opto_common_ground, doc="docs/rules/高压隔离.md"),
        RuleDescriptor(RuleSpec("isolation.shunt_common_ground", "hv_isolation",
                                "采样回流共地核对", "high", safety_critical=True),
                       _shunt_common_ground, doc="docs/rules/高压隔离.md"),
        RuleDescriptor(RuleSpec("isolation.relay_contact_domain", "hv_isolation",
                                "继电器触点隔离区核对", "medium", safety_critical=True),
                       _relay_contact_domain, doc="docs/rules/高压隔离.md"),
        RuleDescriptor(RuleSpec("isolation.comm_interface_uninsulated", "hv_isolation",
                                "通信接口隔离核对", "medium", safety_critical=True),
                       _comm_interface_uninsulated, doc="docs/rules/高压隔离.md"),
        RuleDescriptor(RuleSpec("isolation.hv_divider_single_resistor", "hv_isolation",
                                "高压分压上臂串联核对", "medium", safety_critical=True),
                       _hv_divider_single_resistor, doc="docs/rules/高压隔离.md"),
    ]
