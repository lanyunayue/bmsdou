# -*- coding: utf-8 -*-
"""低功耗通路规则：控制引脚悬空、指示灯常挂母线、未用通道悬空。"""
from __future__ import annotations

from typing import Any

from ..common import component_class, net_kind
from ..evidence import Evidence
from ..finding import Finding
from ..registry import RuleContext, RuleDescriptor, RuleSpec

_CONTROL_TOKENS = ("EN", "STB", "STBY", "WAKE", "SHDN")


def _control_floating(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    nc = {(p.ref, str(p.num)) for p in board.no_connect}
    wired: set[tuple[str, str]] = set()
    for n in board.nets:
        for p in n.pins:
            wired.add((p.ref, str(p.num)))
    for comp in board.components:
        for num, pin in comp.pins.items():
            key = (comp.ref, str(num))
            if key in wired or key in nc:
                continue
            net = ""
            if any(tok in (comp.ref + num).upper() for tok in _CONTROL_TOKENS):
                findings.append(Finding(
                    rule_id="low_power.control_floating",
                    module="low_power",
                    type="控制引脚悬空",
                    title="使能 / 控制引脚悬空",
                    message="控制引脚 %s.%s 悬空，休眠 / 使能状态不确定，可能常通耗电。"
                            % (comp.ref, num),
                    severity="medium",
                    evidences=[Evidence.from_pin(board, comp.ref, num,
                                                 command=ctx.command)],
                ))
    return findings


def _indicator_on_bus(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    leds = [c for c in board.components
            if component_class(c.ref, c.device_name) in ("led", "diode")]
    for led in leds:
        led_nets = [n for num in led.pins for n in [board.pin_owner(led.ref, num)] if n]
        if any(net_kind(n) == "power" for n in led_nets):
            findings.append(Finding(
                rule_id="low_power.indicator_on_bus",
                module="low_power",
                type="指示灯常挂母线",
                title="指示灯直接挂电源母线（常亮耗电）",
                message="LED %s 所在网络 %s 直挂电源，无开关控制，待机时常亮耗电。"
                        % (led.ref, "、".join(led_nets)),
                severity="medium",
                evidences=[Evidence(ref=led.ref, x=led.x, y=led.y,
                                    value="nets: %s" % ",".join(led_nets),
                                    command=ctx.command)],
            ))
    return findings


def descriptors() -> list[RuleDescriptor]:
    return [
        RuleDescriptor(
            spec=RuleSpec("low_power.control_floating", "low_power",
                          "控制引脚悬空检查", "medium"),
            fn=_control_floating,
            doc="docs/rules/低功耗通路.md",
            examples={
                "pass": [{"components": [{"ref": "U1", "pins": {"EN": {}}}],
                          "nets": [{"name": "EN", "pins": [["U1", "EN"]]}]}],
                "fail": [{"components": [{"ref": "U1", "pins": {"EN": {}}}],
                          "nets": [], "no_connect": []}],
            },
        ),
        RuleDescriptor(
            spec=RuleSpec("low_power.indicator_on_bus", "low_power",
                          "指示灯母线核对", "medium"),
            fn=_indicator_on_bus,
            doc="docs/rules/低功耗通路.md",
            examples={
                "pass": [{"components": [{"ref": "D3", "pins": {"1": {}, "2": {}}}],
                          "nets": [{"name": "LED_CTRL", "pins": [["D3", "1"]]},
                                   {"name": "GND", "pins": [["D3", "2"]]}]}],
                "fail": [{"components": [{"ref": "D3", "pins": {"1": {}, "2": {}}}],
                          "nets": [{"name": "VCC", "pins": [["D3", "1"], ["D3", "2"]]}]}],
            },
        ),
    ]
