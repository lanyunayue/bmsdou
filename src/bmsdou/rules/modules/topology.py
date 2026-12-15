# -*- coding: utf-8 -*-
"""拓扑网表规则（阶段 3R）：按引脚角色判定关键引脚处理与驱动串阻。

引脚角色来自器件库类别 + 引脚名约定（数据手册命名），不引用具体位号。
"""
from __future__ import annotations

import re
from typing import Any

from ..circuit import is_ground, pin_nets, net_pins
from ..evidence import Evidence
from ..finding import Finding
from ..registry import RuleContext, RuleDescriptor, RuleSpec

# 按器件类别登记「必须显式处理」的引脚名。
CRITICAL_PINS = {
    "mcu": {"NRST": "复位引脚", "RESET": "复位引脚", "BOOT0": "启动配置引脚",
            "BOOT1": "启动配置引脚"},
    "driver": {"COM": "内部钳位二极管公共端"},
    "ic": {"VREF": "参考电压引脚", "S": "工作模式选择引脚", "RS": "工作模式选择引脚"},
}
GPIO = re.compile(r"^P[A-Z]\d+")
DRIVER_INPUT = re.compile(r"^\dB$")


def _unconnected(board: Any) -> set[tuple[str, str]]:
    wired = {(p.ref, str(p.num)) for n in board.nets for p in n.pins}
    nc = {(p.ref, str(p.num)) for p in board.no_connect}
    out: set[tuple[str, str]] = set()
    for comp in board.components:
        for num in comp.pins:
            key = (comp.ref, str(num))
            if key not in wired:
                out.add(key)  # 既未接线，无论是否标 NC，都算未处理
    out |= nc
    return out


def _critical_pins(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    loose = _unconnected(board)
    for comp in board.components:
        cls = ctx.lib.class_of(comp.device_name, comp.ref)
        table = CRITICAL_PINS.get(cls, {})
        for num, pin in comp.pins.items():
            name = (pin.name or "").upper()
            if (comp.ref, str(num)) not in loose or name not in table:
                continue
            findings.append(Finding(
                rule_id="topology.critical_pin_unconnected",
                module="topology",
                type="关键控制引脚悬空",
                title="关键引脚未连接",
                message="%s（%s）的 %s 引脚 %s 未接任何网络，%s 未处理，"
                        "工作状态不确定。"
                        % (comp.ref, cls, name, num, table[name]),
                severity="high",
                evidences=[Evidence.from_pin(board, comp.ref, num,
                                             value="引脚名 %s" % name,
                                             command=ctx.command)],
            ))
    return findings


def _crystal_gnd(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    loose = _unconnected(board)
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "crystal":
            continue
        for num, pin in comp.pins.items():
            name = (pin.name or "").upper()
            if not name.startswith("GND") or (comp.ref, str(num)) not in loose:
                continue
            findings.append(Finding(
                rule_id="topology.crystal_gnd_unconnected",
                module="topology",
                type="晶振外壳地未接",
                title="晶振接地引脚未接地",
                message="%s（晶振）的 %s 脚未接地，外壳屏蔽与回流路径缺失。"
                        % (comp.ref, num),
                severity="medium",
                evidences=[Evidence.from_pin(board, comp.ref, num,
                                             value="引脚名 %s" % name,
                                             command=ctx.command)],
            ))
    return findings


def _driver_series_resistor(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    for net in board.nets:
        pins = [(p.ref, str(p.num)) for p in net.pins]
        if len(pins) != 2:
            continue
        ends = []
        for ref, num in pins:
            comp = board.find_component(ref)
            if comp is None:
                ends = []
                break
            cls = ctx.lib.class_of(comp.device_name, ref)
            name = (comp.pins[num].name or "").upper() if num in comp.pins else ""
            ends.append((ref, num, cls, name))
        gpio = [e for e in ends if e[2] == "mcu" and GPIO.match(e[3])]
        driver = [e for e in ends if e[2] == "driver" and DRIVER_INPUT.match(e[3])]
        if not gpio or not driver:
            continue
        g, d = gpio[0], driver[0]
        findings.append(Finding(
            rule_id="topology.driver_series_resistor",
            module="topology",
            type="驱动输入缺限流电阻",
            title="MCU 直驱负载输入且无串阻",
            message="%s.%s 直接连到 %s.%s（网络 %s），中间无串联限流电阻，"
                    "异常时易拉伤 IO。"
                    % (g[0], g[1], d[0], d[1], net.name),
            severity="medium",
            evidences=[Evidence.from_pin(board, g[0], g[1], command=ctx.command),
                       Evidence.from_pin(board, d[0], d[1], command=ctx.command)],
        ))
    return findings


def _single_pin_nets(board: Any, ctx: RuleContext) -> list[Finding]:
    if not ctx.threshold("single_pin_net_warn", True):
        return []
    out: list[Finding] = []
    for net in board.nets:
        if len(net.pins) != 1:
            continue
        ref, num = net.pins[0].ref, net.pins[0].num
        severity = "high" if is_ground(net.name) else "medium"
        out.append(Finding(
            rule_id="topology.single_pin_net", module="topology",
            type="单端网络", title="网络只连接一个引脚",
            message="网络 %s 仅挂在 %s.%s，未形成回路。" % (net.name, ref, num),
            severity=severity,
            evidences=[Evidence.from_pin(board, ref, num, net=net.name,
                                         command=ctx.command)],
        ))
    return out


def _duplicate_refs(board: Any, ctx: RuleContext) -> list[Finding]:
    seen: dict[str, int] = {}
    for comp in board.components:
        seen[comp.ref] = seen.get(comp.ref, 0) + 1
    return [
        Finding(rule_id="topology.duplicate_ref", module="topology",
                type="位号重复", title="存在重复位号",
                message="位号 %s 出现 %d 次。" % (ref, count), severity="high",
                evidences=[Evidence(ref=ref, command=ctx.command)])
        for ref, count in seen.items() if count > 1
    ]


def descriptors() -> list[RuleDescriptor]:
    return [
        RuleDescriptor(RuleSpec("topology.critical_pin_unconnected", "topology",
                                "关键引脚处理核对", "high"),
                       _critical_pins, doc="docs/rules/拓扑网表.md"),
        RuleDescriptor(RuleSpec("topology.crystal_gnd_unconnected", "topology",
                                "晶振外壳地核对", "medium"),
                       _crystal_gnd, doc="docs/rules/拓扑网表.md"),
        RuleDescriptor(RuleSpec("topology.driver_series_resistor", "topology",
                                "驱动串阻核对", "medium"),
                       _driver_series_resistor, doc="docs/rules/拓扑网表.md"),
        RuleDescriptor(RuleSpec("topology.single_pin_net", "topology",
                                "单端网络检查", "medium"),
                       _single_pin_nets, doc="docs/rules/拓扑网表.md"),
        RuleDescriptor(RuleSpec("topology.duplicate_ref", "topology",
                                "位号唯一性检查", "high"),
                       _duplicate_refs, doc="docs/rules/拓扑网表.md"),
    ]
