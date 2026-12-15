# -*- coding: utf-8 -*-
"""布局与 SI 规则（阶段 3R）：只用原理图可判定的连接结构，不拿符号坐标当布局。

判定的是「连接方式对不对」：采样是否四线、终端阻值是否标准、晶振负载是否成对、
运放输入前是否有 RC / 差分网络。
"""
from __future__ import annotations

import re
from typing import Any

from ..circuit import is_ground, pin_net, pin_nets, rail_voltage
from ..evidence import Evidence
from ..finding import Finding
from ..registry import RuleContext, RuleDescriptor, RuleSpec

OPAMP_INPUTS = re.compile(r"^\dIN[+-]$")
GPIO_ANALOG = re.compile(r"^P[A-C]\d+")


def _pin_on_net(board: Any, ref: str, net: str) -> str:
    for num, value in pin_nets(board, ref).items():
        if value == net:
            return str(num)
    return ""


def _shunt_nets(board: Any, ref: str, ctx: RuleContext) -> tuple[set[str], set[str]]:
    """分流电阻的（功率脚网络, 采样脚网络）。"""
    sense = {str(p) for p in (ctx.lib.get(board.component(ref).device_name,
                                         "sense_pins") or [])}
    power_nets, sense_nets = set(), set()
    for num, net in pin_nets(board, ref).items():
        if not net:
            continue
        (sense_nets if num in sense else power_nets).add(net)
    return power_nets, sense_nets


def _opamp_input_pins(board: Any, ctx: RuleContext) -> list[tuple[str, str, str]]:
    out = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "opamp":
            continue
        for num, pin in comp.pins.items():
            if OPAMP_INPUTS.match((pin.name or "").upper()):
                out.append((comp.ref, num, pin_net(board, comp.ref, num)))
    return out


def _kelvin_missing(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "shunt":
            continue
        power_nets, sense_nets = _shunt_nets(board, comp.ref, ctx)
        if sense_nets:
            continue  # 已有独立采样脚（四线）
        amp_inputs = [(r, n) for r, n, net in _opamp_input_pins(board, ctx)
                      if net in power_nets]
        if not amp_inputs:
            continue
        evidences = [Evidence.from_pin(board, comp.ref, num, command=ctx.command)
                     for num in comp.pins]
        evidences += [Evidence.from_pin(board, r, n, command=ctx.command)
                      for r, n in amp_inputs]
        findings.append(Finding(
            rule_id="layout.kelvin_missing",
            module="layout_si",
            type="分流电阻未采用开尔文连接",
            title="电流采样取自功率网络，未做四线开尔文",
            message="%s 为两端分流电阻，采样输入（%s）直接取在功率网络上，"
                    "功率电流与采样电流共用同一段铜箔，采样精度受走线电阻污染。"
                    % (comp.ref, "、".join("%s.%s" % pair for pair in amp_inputs)),
            severity="high",
            evidences=evidences,
        ))
    return findings


def _diff_amp_missing(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "shunt":
            continue
        power_nets, _ = _shunt_nets(board, comp.ref, ctx)
        if len(power_nets) < 2:
            continue
        hits = [(r, n) for r, n, net in _opamp_input_pins(board, ctx) if net in power_nets]
        if len(hits) < 2:
            continue
        findings.append(Finding(
            rule_id="layout.diff_amp_missing",
            module="layout_si",
            type="电流采样运放无差分抑制",
            title="运放输入直接跨接分流电阻，缺差分放大网络",
            message="运放输入（%s）直接跨在 %s 两端，中间无串阻与匹配网络，"
                    "共模电压直接进入输入端，无共模抑制能力。"
                    % ("、".join("%s.%s" % pair for pair in hits), comp.ref),
            severity="medium",
            evidences=[Evidence.from_pin(board, r, n, value="输入直连功率端",
                                         command=ctx.command) for r, n in hits],
        ))
    return findings


def _can_termination(board: Any, ctx: RuleContext) -> list[Finding]:
    nominal = float(ctx.threshold("can_term_ohm", 120.0))
    tol = float(ctx.threshold("can_term_tolerance", 0.05))
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "resistor":
            continue
        nets = {n.upper() for n in pin_nets(board, comp.ref).values() if n}
        if not ({"CANH", "CANL"} <= nets):
            continue
        value = float(ctx.lib.get(comp.device_name, "resistance", 0.0) or 0.0)
        if abs(value - nominal) <= nominal * tol:
            continue
        findings.append(Finding(
            rule_id="layout.can_termination",
            module="layout_si",
            type="CAN 终端电阻取值错误",
            title="CAN 终端电阻偏离标准值",
            message="%s 跨接在 CANH/CANL 作终端电阻，取值 %.0fΩ，偏离标准 %.0fΩ"
                    "（容差 %.0f%%）。" % (comp.ref, value, nominal, tol * 100),
            severity="medium",
            evidences=[Evidence.from_pin(board, comp.ref, num,
                                         value="%.0fΩ" % value,
                                         command=ctx.command)
                       for num in comp.pins],
        ))
    return findings


def _crystal_load_caps(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "crystal":
            continue
        expected = int(ctx.lib.get(comp.device_name, "load_caps", 2) or 2)
        signal_pins: list[str] = []
        for num, pin in comp.pins.items():
            name = (pin.name or "").upper()
            if name.startswith("GND"):
                continue
            if pin_net(board, comp.ref, num):
                signal_pins.append(num)
        covered = 0
        for num in signal_pins:
            net = pin_net(board, comp.ref, num)
            has_cap = False
            for ref, _ in [(p.ref, p.num) for n in board.nets if n.name == net
                           for p in n.pins]:
                cap = board.find_component(ref)
                if cap is None or ctx.lib.class_of(cap.device_name, ref) != "capacitor":
                    continue
                others = [n for n in pin_nets(board, ref).values() if n != net]
                if any(is_ground(n) for n in others):
                    has_cap = True
                    break
            covered += 1 if has_cap else 0
        if covered >= min(expected, len(signal_pins)):
            continue
        findings.append(Finding(
            rule_id="layout.crystal_load_caps",
            module="layout_si",
            type="晶振负载电容缺失",
            title="晶振负载电容不成对",
            message="%s 两端可用负载电容 %d 颗，少于所需 %d 颗，起振与频率不可控。"
                    % (comp.ref, covered, expected),
            severity="medium",
            evidences=[Evidence.from_pin(board, comp.ref, num, command=ctx.command)
                       for num in signal_pins],
        ))
    return findings


def _divider_legs(board: Any, net: str, ctx: RuleContext) -> tuple[str, str]:
    """net 上来自电源轨的电阻与去地的电阻各一颗：(上位号, 下位号)。"""
    upper = lower = ""
    for ref, _ in [(p.ref, p.num) for n in board.nets if n.name == net
                   for p in n.pins]:
        comp = board.find_component(ref)
        if comp is None:
            continue
        if ctx.lib.class_of(comp.device_name, ref) != "resistor":
            continue
        others = [n for n in pin_nets(board, ref).values() if n and n != net]
        if not others:
            continue
        if is_ground(others[0]):
            lower = lower or ref
        elif rail_voltage(others[0], ctx) not in (None, 0.0):
            upper = upper or ref
    return upper, lower


def _adc_rc_filter(board: Any, ctx: RuleContext) -> list[Finding]:
    """ADC 采样点：分压中点直接进 MCU 引脚、且无对地电容 → 缺 RC。"""
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "mcu":
            continue
        for num, pin in comp.pins.items():
            name = (pin.name or "").upper()
            if not GPIO_ANALOG.match(name):
                continue
            net = pin_net(board, comp.ref, num)
            if not net:
                continue
            upper, lower = _divider_legs(board, net, ctx)
            if not upper or not lower:
                continue  # 不是分压中点，不做判定
            has_cap = False
            for ref, _ in [(p.ref, p.num) for n in board.nets if n.name == net
                           for p in n.pins]:
                if ref == comp.ref:
                    continue
                cap = board.find_component(ref)
                if cap is None or ctx.lib.class_of(cap.device_name, ref) != "capacitor":
                    continue
                others = [n for n in pin_nets(board, ref).values() if n and n != net]
                if any(is_ground(n) for n in others):
                    has_cap = True
            if has_cap:
                continue
            evidences = [Evidence.from_pin(board, comp.ref, num, net=net,
                                           command=ctx.command)]
            evidences.append(Evidence.from_pin(board, lower, _pin_on_net(
                board, lower, net), net=net, command=ctx.command))
            findings.append(Finding(
                rule_id="layout.adc_rc_filter",
                module="layout_si",
                type="ADC 采样线无 RC 滤波",
                title="ADC 输入缺少 RC 低通",
                message="分压中点 %s（%s+%s）直接进 %s.%s（%s），既无串联电阻也无对地电容，"
                        "采样线直接暴露在开关噪声下。"
                        % (net, upper, lower, comp.ref, num, name),
                severity="medium",
                evidences=evidences,
            ))
    return findings


def descriptors() -> list[RuleDescriptor]:
    return [
        RuleDescriptor(RuleSpec("layout.kelvin_missing", "layout_si",
                                "开尔文连接核对", "high"),
                       _kelvin_missing, doc="docs/rules/布局SI.md"),
        RuleDescriptor(RuleSpec("layout.diff_amp_missing", "layout_si",
                                "差分采样结构核对", "medium"),
                       _diff_amp_missing, doc="docs/rules/布局SI.md"),
        RuleDescriptor(RuleSpec("layout.can_termination", "layout_si",
                                "CAN 终端阻值核对", "medium"),
                       _can_termination, doc="docs/rules/布局SI.md"),
        RuleDescriptor(RuleSpec("layout.crystal_load_caps", "layout_si",
                                "晶振负载电容核对", "medium"),
                       _crystal_load_caps, doc="docs/rules/布局SI.md"),
        RuleDescriptor(RuleSpec("layout.adc_rc_filter", "layout_si",
                                "ADC 采样 RC 核对", "medium"),
                       _adc_rc_filter, doc="docs/rules/布局SI.md"),
    ]
