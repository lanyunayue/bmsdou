# -*- coding: utf-8 -*-
"""低功耗通路规则（阶段 3R）：判待机 / 休眠态是否还存在常通耗电通路。

判定口径：从电源轨出发是否存在不经过任何开关器件、直通地的支路；以及线性
稳压的压降损耗、未用通道未端接。
"""
from __future__ import annotations

import re
from typing import Any

from ..circuit import (
    is_ground, pin_net, pin_nets, rail_voltage, trace_series,
)
from ..evidence import Evidence
from ..finding import Finding
from ..registry import RuleContext, RuleDescriptor, RuleSpec

CHANNEL_PIN = re.compile(r"^(\d)(IN\+|IN-|OUT)$")


def _pin_on(board: Any, ref: str, predicate) -> str:
    for num, net in pin_nets(board, ref).items():
        if net and predicate(net):
            return num
    return ""


def _divider_always_on(board: Any, ctx: RuleContext) -> list[Finding]:
    limit_ma = float(ctx.threshold("divider_max_quiescent_ma", 1.0))
    seen: set[frozenset[str]] = set()
    findings: list[Finding] = []
    for net in board.nets:
        source = rail_voltage(net.name, ctx)
        if source is None or source <= 0:
            continue
        # 电源轨上往往挂多条支路，逐颗电阻作起点分别追踪，避免漏判。
        firsts = [ref for ref, _ in [(p.ref, p.num) for p in net.pins]
                  if board.find_component(ref) is not None
                  and ctx.lib.class_of(board.find_component(ref).device_name, ref) == "resistor"]
        for first in firsts:
            branch = trace_series(board, net.name, ctx.lib, ctx, first_ref=first)
            if branch is None or not branch.refs or branch.end_v != 0.0:
                continue
            if branch.led_vf is not None:
                continue  # 含 LED 的支路由指示灯规则单列，避免重复计耗电
            key = frozenset(branch.refs)
            if key in seen:
                continue
            seen.add(key)
            current_ma = branch.current() * 1000
            if current_ma <= limit_ma:
                continue
            first_pin = _pin_on(board, branch.refs[0],
                                lambda n: rail_voltage(n, ctx) is not None)
            last = _pin_on(board, branch.refs[-1], is_ground)
            evidences = []
            if first_pin:
                evidences.append(Evidence.from_pin(board, branch.refs[0], first_pin,
                                                   value="%.1fV" % source,
                                                   command=ctx.command))
            if last:
                evidences.append(Evidence.from_pin(board, branch.refs[-1], last,
                                                   value="%.1fmA" % current_ma,
                                                   command=ctx.command))
            findings.append(Finding(
                rule_id="low_power.divider_always_on",
                module="low_power",
                type="分压采样通路无关断开关",
                title="电阻分压支路常接电源，休眠无法关断",
                message="%s 串联支路直接从 %.1fV 经纯电阻到地，静态电流 %.2fmA，"
                        "全程无开关器件，休眠期持续耗电。"
                        % ("+".join(branch.refs), source, current_ma),
                severity="high",
                evidences=evidences,
            ))
    return findings


def _led_always_on(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "led":
            continue
        cathode = _pin_on(board, comp.ref, is_ground)
        if not cathode:
            continue
        anode_net = ""
        for num, net in pin_nets(board, comp.ref).items():
            if num != cathode and net:
                anode_net = net
        if not anode_net:
            continue
        for ref, _ in [(p.ref, p.num) for n in board.nets if n.name == anode_net
                       for p in n.pins]:
            if ref == comp.ref:
                continue
            node = board.find_component(ref)
            if node is None or ctx.lib.class_of(node.device_name, ref) != "resistor":
                continue
            other = [n for n in pin_nets(board, ref).values() if n and n != anode_net]
            if not other or rail_voltage(other[0], ctx) in (None, 0.0):
                continue
            findings.append(Finding(
                rule_id="low_power.led_always_on",
                module="low_power",
                type="指示灯常亮耗电",
                title="指示灯经限流电阻直挂电源母线",
                message="%s 经 %s 直接挂在 %s 上，无 MCU 或开关控制，"
                        "待机时常亮耗电。" % (comp.ref, ref, other[0]),
                severity="medium",
                evidences=[
                    Evidence.from_pin(board, ref, _pin_on(
                        board, ref, lambda n: n == other[0]), command=ctx.command),
                    Evidence.from_pin(board, comp.ref, cathode, command=ctx.command),
                ],
            ))
            break
    return findings


def _opto_input_always_on(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "optocoupler":
            continue
        anode = cathode = ""
        for num, pin in comp.pins.items():
            name = (pin.name or "").upper()
            if name in ("AN", "A"):
                anode = num
            if name in ("CAT", "K"):
                cathode = num
        if not anode or not cathode:
            continue
        if not is_ground(pin_net(board, comp.ref, cathode)):
            continue  # 阴极受控，不算常通
        anode_net = pin_net(board, comp.ref, anode)
        for ref, _ in [(p.ref, p.num) for n in board.nets if n.name == anode_net
                       for p in n.pins]:
            if ref == comp.ref:
                continue
            node = board.find_component(ref)
            if node is None or ctx.lib.class_of(node.device_name, ref) != "resistor":
                continue
            other = [n for n in pin_nets(board, ref).values() if n and n != anode_net]
            if not other or rail_voltage(other[0], ctx) in (None, 0.0):
                continue
            findings.append(Finding(
                rule_id="low_power.opto_input_always_on",
                module="low_power",
                type="光耦输入侧常通",
                title="光耦输入侧经电阻直挂电源，阴极常接地",
                message="%s 输入侧经 %s 直接取自 %s，阴极直接接地，无开关控制，"
                        "输入侧常通耗电。" % (comp.ref, ref, other[0]),
                severity="medium",
                evidences=[
                    Evidence.from_pin(board, ref, _pin_on(
                        board, ref, lambda n: n == other[0]), command=ctx.command),
                    Evidence.from_pin(board, comp.ref, cathode, command=ctx.command),
                ],
            ))
            break
    return findings


def _relay_freewheel(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "relay":
            continue
        coil_pins = [str(p) for p in (ctx.lib.get(comp.device_name, "coil_pins") or [])]
        coil_nets = {num: pin_net(board, comp.ref, num) for num in coil_pins}
        supply_nets = {n for n in coil_nets.values()
                       if n and rail_voltage(n, ctx) not in (None, 0.0)}
        driven_nets = {n for n in coil_nets.values() if n and n not in supply_nets}
        if not driven_nets:
            continue
        has_freewheel = False
        for net in driven_nets:
            for ref, _ in [(p.ref, p.num) for n in board.nets if n.name == net
                           for p in n.pins]:
                if ref == comp.ref:
                    continue
                node = board.find_component(ref)
                if node is None or ctx.lib.class_of(node.device_name, ref) not in ("diode", "tvs"):
                    continue
                other = [n for n in pin_nets(board, ref).values() if n and n != net]
                if other and other[0] in supply_nets:
                    has_freewheel = True
        if has_freewheel:
            continue

        com_ref, com_pin = "", ""
        for other in board.components:
            if ctx.lib.class_of(other.device_name, other.ref) != "driver":
                continue
            for num, pin in other.pins.items():
                if (pin.name or "").upper() == "COM" and ctx.lib.get(
                        other.device_name, "channels"):
                    if not pin_net(board, other.ref, num):
                        com_ref, com_pin = other.ref, num
        if not com_ref:
            continue  # 驱动钳位端已接好，反电动势有内部泄放

        driven_pin = next(num for num, n in coil_nets.items() if n in driven_nets)
        findings.append(Finding(
            rule_id="low_power.relay_freewheel_missing",
            module="low_power",
            type="继电器线圈反电动势无泄放路径",
            title="感性负载缺少续流路径",
            message="%s 线圈两端无并联续流二极管，驱动 %s 的 COM 钳位端（%s）也未连接，"
                    "关断瞬间反电动势无处泄放。" % (comp.ref, com_ref, com_pin),
            severity="high",
            evidences=[Evidence.from_pin(board, comp.ref, driven_pin, command=ctx.command),
                       Evidence.from_pin(board, com_ref, com_pin, command=ctx.command)],
        ))
    return findings


def _ldo_dropout(board: Any, ctx: RuleContext) -> list[Finding]:
    limit = float(ctx.threshold("ldo_max_dropout", 5.0))
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "ldo":
            continue
        vin_pin = vout_pin = ""
        for num, pin in comp.pins.items():
            name = (pin.name or "").upper()
            if name in ("VIN", "IN"):
                vin_pin = num
            if name in ("VOUT", "OUT"):
                vout_pin = num
        if not vin_pin or not vout_pin:
            continue
        vin_net = pin_net(board, comp.ref, vin_pin)
        vout_net = pin_net(board, comp.ref, vout_pin)
        vin = rail_voltage(vin_net, ctx)
        vout = rail_voltage(vout_net, ctx)
        if vin is None or vout is None or vout <= 0:
            continue
        drop = vin - vout
        if drop <= limit:
            continue
        findings.append(Finding(
            rule_id="low_power.ldo_dropout",
            module="low_power",
            type="LDO 压降过大",
            title="线性稳压压降过大、效率过低",
            message="%s 从 %.1fV 线性降到 %.1fV，压降 %.1fV，效率约 %.0f%%，"
                    "多余功率全部转为热量，休眠期仍持续损耗。"
                    % (comp.ref, vin, vout, drop, vout / vin * 100),
            severity="medium",
            evidences=[Evidence.from_pin(board, comp.ref, vin_pin,
                                         value="%.1fV" % vin, command=ctx.command),
                       Evidence.from_pin(board, comp.ref, vout_pin,
                                         value="%.1fV" % vout, command=ctx.command)],
        ))
    return findings


def _unused_opamp_channel(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "opamp":
            continue
        channels: dict[str, list[str]] = {}
        for num, pin in comp.pins.items():
            m = CHANNEL_PIN.match((pin.name or "").upper())
            if m:
                channels.setdefault(m.group(1), []).append(num)
        for ch, pins in sorted(channels.items()):
            if len(pins) < 3:
                continue
            if any(pin_net(board, comp.ref, num) for num in pins):
                continue
            findings.append(Finding(
                rule_id="low_power.unused_opamp_channel",
                module="low_power",
                type="未用运放通道输入悬空",
                title="未用运放通道未端接",
                message="%s 的第 %s 通道（引脚 %s）三端全部悬空，"
                        "输入偏置不确定，静态电流持续消耗。"
                        % (comp.ref, ch, ",".join(sorted(pins))),
                severity="low",
                evidences=[Evidence.from_pin(board, comp.ref, num, command=ctx.command)
                           for num in sorted(pins)],
            ))
    return findings


def descriptors() -> list[RuleDescriptor]:
    return [
        RuleDescriptor(RuleSpec("low_power.divider_always_on", "low_power",
                                "分压支路常通核对", "high"),
                       _divider_always_on, doc="docs/rules/低功耗通路.md"),
        RuleDescriptor(RuleSpec("low_power.led_always_on", "low_power",
                                "指示灯常亮核对", "medium"),
                       _led_always_on, doc="docs/rules/低功耗通路.md"),
        RuleDescriptor(RuleSpec("low_power.opto_input_always_on", "low_power",
                                "光耦输入常通核对", "medium"),
                       _opto_input_always_on, doc="docs/rules/低功耗通路.md"),
        RuleDescriptor(RuleSpec("low_power.relay_freewheel_missing", "low_power",
                                "感性负载续流核对", "high"),
                       _relay_freewheel, doc="docs/rules/低功耗通路.md"),
        RuleDescriptor(RuleSpec("low_power.ldo_dropout", "low_power",
                                "线性稳压压降核对", "medium"),
                       _ldo_dropout, doc="docs/rules/低功耗通路.md"),
        RuleDescriptor(RuleSpec("low_power.unused_opamp_channel", "low_power",
                                "未用运放通道核对", "low"),
                       _unused_opamp_channel, doc="docs/rules/低功耗通路.md"),
    ]
