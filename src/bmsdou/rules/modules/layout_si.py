# -*- coding: utf-8 -*-
"""布局与 SI 规则：器件重合、去耦电容距离。"""
from __future__ import annotations

from typing import Any

from ..common import component_class, distance, net_kind
from ..evidence import Evidence
from ..finding import Finding
from ..registry import RuleContext, RuleDescriptor, RuleSpec


def _overlap(board: Any, ctx: RuleContext) -> list[Finding]:
    tol = float(ctx.threshold("overlap_tolerance", 2.0))
    findings: list[Finding] = []
    comps = board.components
    for i, a in enumerate(comps):
        for b in comps[i + 1:]:
            if distance(a.x, a.y, b.x, b.y) <= tol:
                findings.append(Finding(
                    rule_id="layout.component_overlap",
                    module="layout_si",
                    type="器件坐标重合",
                    title="器件位置重叠",
                    message="%s 与 %s 坐标重合（容差 %.0f），布局存在叠放。"
                            % (a.ref, b.ref, tol),
                    severity="high",
                    evidences=[Evidence(ref=a.ref, x=a.x, y=a.y, command=ctx.command),
                               Evidence(ref=b.ref, x=b.x, y=b.y, command=ctx.command)],
                ))
    return findings


def _decouple_distance(board: Any, ctx: RuleContext) -> list[Finding]:
    limit = float(ctx.threshold("decouple_max_distance", 140.0))
    caps = [c for c in board.components
            if component_class(c.ref, c.device_name) == "capacitor"]
    ics = [c for c in board.components
           if component_class(c.ref, c.device_name) == "ic"]
    findings: list[Finding] = []
    for cap in caps:
        cap_nets = [board.pin_owner(cap.ref, num) for num in cap.pins]
        if not any(net_kind(n) == "power" for n in cap_nets if n):
            continue
        for ic in ics:
            d = distance(cap.x, cap.y, ic.x, ic.y)
            if d > limit:
                findings.append(Finding(
                    rule_id="layout.decouple_distance",
                    module="layout_si",
                    type="去耦电容距离过远",
                    title="去耦电容距供电 IC 过远",
                    message="电容 %s 距 IC %s 约 %.0f（10mil），超过去耦距离阈值 %.0f。"
                            % (cap.ref, ic.ref, d, limit),
                    severity="medium",
                    evidences=[Evidence(ref=cap.ref, x=cap.x, y=cap.y, command=ctx.command),
                               Evidence(ref=ic.ref, x=ic.x, y=ic.y, command=ctx.command)],
                ))
                break
    return findings


def descriptors() -> list[RuleDescriptor]:
    return [
        RuleDescriptor(
            spec=RuleSpec("layout.component_overlap", "layout_si",
                          "器件重合检查", "high"),
            fn=_overlap,
            doc="docs/rules/布局SI.md",
            examples={
                "pass": [{"components": [{"ref": "U1", "x": 0, "y": 0},
                                        {"ref": "R1", "x": 100, "y": 0}]}],
                "fail": [{"components": [{"ref": "U1", "x": 0, "y": 0},
                                         {"ref": "R1", "x": 1, "y": 1}]}],
            },
        ),
        RuleDescriptor(
            spec=RuleSpec("layout.decouple_distance", "layout_si",
                          "去耦电容距离核对", "medium"),
            fn=_decouple_distance,
            doc="docs/rules/布局SI.md",
            examples={
                "pass": [{"components": [{"ref": "C1", "x": 0, "y": 0, "pins": {"1": {}, "2": {}}},
                                         {"ref": "U1", "x": 20, "y": 0, "pins": {"1": {}}}],
                          "nets": [{"name": "VCC", "pins": [["C1", "1"], ["U1", "1"]]},
                                   {"name": "GND", "pins": [["C1", "2"]]}]}],
                "fail": [{"components": [{"ref": "C1", "x": 0, "y": 0, "pins": {"1": {}, "2": {}}},
                                         {"ref": "U1", "x": 300, "y": 0, "pins": {"1": {}}}],
                          "nets": [{"name": "VCC", "pins": [["C1", "1"], ["U1", "1"]]},
                                   {"name": "GND", "pins": [["C1", "2"]]}]}],
            },
        ),
    ]
