# -*- coding: utf-8 -*-
"""高压隔离规则（安全关键，不可被配置关闭 / 降级）。

核对隔离器件（光耦 / 继电器）两侧是否共地共连，以及高低压域器件间距是否
满足最小隔离距离。本模块在配置中标记为 safety_critical，优先级链拦截越权
关闭与降级。
"""
from __future__ import annotations

from typing import Any

from ..common import component_class, distance, net_kind, net_pins
from ..evidence import Evidence
from ..finding import Finding
from ..registry import RuleContext, RuleDescriptor, RuleSpec

_ISOLATION_CLASSES = {"optocoupler", "relay"}


def _common_domain(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    for comp in board.components:
        if component_class(comp.ref, comp.device_name) not in _ISOLATION_CLASSES:
            continue
        gnd_pins: list[str] = []
        gnd_nets: list[str] = []
        for num in comp.pins:
            net = board.pin_owner(comp.ref, num)
            if net and net_kind(net) == "gnd":
                gnd_pins.append(num)
                if net not in gnd_nets:
                    gnd_nets.append(net)
        # 两侧各有引脚接地（≥2 个接地引脚）即视为共地打通。
        if len(gnd_pins) >= 2:
            findings.append(Finding(
                rule_id="isolation.common_domain",
                module="hv_isolation",
                type="隔离两侧共地",
                title="隔离器件两侧共用地网络",
                message="隔离器件 %s 两侧同时挂地网络 %s，隔离屏障被共地打通。"
                        % (comp.ref, "、".join(gnd_nets)),
                severity="high",
                evidences=[Evidence(ref=comp.ref, x=comp.x, y=comp.y,
                                    value="gnd pins: %s" % ",".join(gnd_pins),
                                    command=ctx.command)],
            ))
    return findings


def comp_net_names(board: Any, ref: str) -> list[str]:
    out: list[str] = []
    for n in board.nets:
        if any(p.ref == ref for p in n.pins):
            out.append(n.name)
    return out


def _gap_below_limit(board: Any, ctx: RuleContext) -> list[Finding]:
    limit = float(ctx.threshold("min_isolation_gap", 60.0))
    hv: list[tuple[str, float, float]] = []
    lv: list[tuple[str, float, float]] = []
    for comp in board.components:
        kind = "hv" if any(k in comp.ref.upper() for k in ("BAT", "PACK")) else "lv"
        # 按网络名判定域：器件任一网络为高压母线即归高压侧。
        for n in comp_net_names(board, comp.ref):
            if any(k in n.upper() for k in ("BAT", "PACK", "HV")):
                kind = "hv"
                break
        entry = (comp.ref, comp.x, comp.y)
        (hv if kind == "hv" else lv).append(entry)
    findings: list[Finding] = []
    seen: set[tuple[str, str]] = set()
    for r1, x1, y1 in hv:
        for r2, x2, y2 in lv:
            if distance(x1, y1, x2, y2) >= limit:
                continue
            pair = tuple(sorted((r1, r2)))
            if pair in seen:
                continue
            seen.add(pair)
            findings.append(Finding(
                rule_id="isolation.gap_below_limit",
                module="hv_isolation",
                type="隔离间距不足",
                title="高低压域器件间距低于最小隔离距离",
                message="%s（高压侧）与 %s（低压侧）间距 %.0f，小于阈值 %.0f（10mil）。"
                        % (r1, r2, distance(x1, y1, x2, y2), limit),
                severity="medium",
                evidences=[Evidence(ref=r1, x=x1, y=y1, command=ctx.command),
                           Evidence(ref=r2, x=x2, y=y2, command=ctx.command)],
            ))
    return findings


def descriptors() -> list[RuleDescriptor]:
    return [
        RuleDescriptor(
            spec=RuleSpec("isolation.common_domain", "hv_isolation",
                          "隔离两侧共地核对", "high", safety_critical=True),
            fn=_common_domain,
            doc="docs/rules/高压隔离.md",
            examples={
                "pass": [{"components": [{"ref": "U4", "deviceName": "PC817SB", "pins": {"1": {}, "2": {}, "3": {}, "4": {}}}],
                          "nets": [{"name": "VCC", "pins": [["U4", "1"]]},
                                   {"name": "GND1", "pins": [["U4", "2"]]},
                                   {"name": "OUT", "pins": [["U4", "3"]]},
                                   {"name": "GND2", "pins": [["U4", "4"]]}]}],
                "fail": [{"components": [{"ref": "U4", "deviceName": "PC817SB", "pins": {"1": {}, "2": {}, "3": {}, "4": {}}}],
                          "nets": [{"name": "GND", "pins": [["U4", "1"], ["U4", "4"]]},
                                   {"name": "IN", "pins": [["U4", "2"]]},
                                   {"name": "OUT", "pins": [["U4", "3"]]}]}],
            },
        ),
        RuleDescriptor(
            spec=RuleSpec("isolation.gap_below_limit", "hv_isolation",
                          "高低压隔离间距核对", "medium", safety_critical=True),
            fn=_gap_below_limit,
            doc="docs/rules/高压隔离.md",
            examples={
                "pass": [{"components": [{"ref": "BAT1", "x": 0, "y": 0}, {"ref": "U1", "x": 200, "y": 0}],
                          "nets": [{"name": "BAT", "pins": [["BAT1", "1"]]},
                                   {"name": "VCC", "pins": [["U1", "1"]]}]}],
                "fail": [{"components": [{"ref": "BAT1", "x": 0, "y": 0}, {"ref": "U1", "x": 20, "y": 0}],
                          "nets": [{"name": "BAT", "pins": [["BAT1", "1"]]},
                                   {"name": "VCC", "pins": [["U1", "1"]]}]}],
            },
        ),
    ]
