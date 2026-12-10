# -*- coding: utf-8 -*-
"""BOM 裕量规则：电容配对核对 + 额定参数齐备性复核。

耐压 / 功率 / 击穿电压等裕量核算依赖器件额定参数；v1 阶段额定值来自可选
part_spec（离线基线查表 / 在线 lcsc 查库）。参数缺失时降级为待人工复核，
不在缺参数情况下硬下超限结论（fail-closed，避免误判）。
"""
from __future__ import annotations

from typing import Any

from ..common import component_class, net_kind
from ..evidence import Evidence
from ..finding import Finding
from ..registry import RuleContext, RuleDescriptor, RuleSpec

_RATED_CLASSES = {"resistor", "capacitor", "diode", "fuse", "relay", "ic"}


def _capacitor_pairing(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    for comp in board.components:
        if component_class(comp.ref, comp.device_name) != "capacitor":
            continue
        nets = [board.pin_owner(comp.ref, num) for num in comp.pins]
        nets = [n for n in nets if n]
        if len(set(nets)) == 1 and nets:
            findings.append(Finding(
                rule_id="bom.capacitor_pairing",
                module="bom_margin",
                type="电容两端同网络",
                title="旁路 / 去耦电容两端接在同一网络",
                message="电容 %s 两端同挂 %s，未形成电源—地配对，旁路作用存疑。"
                        % (comp.ref, nets[0]),
                severity="medium",
                evidences=[Evidence(ref=comp.ref, net=nets[0], x=comp.x, y=comp.y,
                                    command=ctx.command)],
            ))
    return findings


def _rating_review(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    for comp in board.components:
        cls = component_class(comp.ref, comp.device_name)
        if cls not in _RATED_CLASSES:
            continue
        spec = ctx.part(comp.ref)
        if spec:  # 已有额定参数，裕量核算在后续版本按阈值规则判定
            continue
        findings.append(Finding(
            rule_id="bom.rating_review",
            module="bom_margin",
            type="额定参数缺失",
            title="器件缺额定参数，裕量待人工复核",
            message="%s（%s）未登记额定电压 / 功率等参数，暂无法自动核算降额裕量，"
                    "请补额定值后复核。" % (comp.ref, cls),
            severity="low",
            confidence="review",
            degraded=True,
            evidences=[Evidence(ref=comp.ref, x=comp.x, y=comp.y,
                                command=ctx.command)],
        ))
    return findings


def descriptors() -> list[RuleDescriptor]:
    return [
        RuleDescriptor(
            spec=RuleSpec("bom.capacitor_pairing", "bom_margin",
                          "电容电源—地配对核对", "medium"),
            fn=_capacitor_pairing,
            doc="docs/rules/BOM裕量.md",
            examples={
                "pass": [{"components": [{"ref": "C1", "pins": {"1": {}, "2": {}}}],
                          "nets": [{"name": "VCC", "pins": [["C1", "1"]]},
                                   {"name": "GND", "pins": [["C1", "2"]]}]}],
                "fail": [{"components": [{"ref": "C1", "pins": {"1": {}, "2": {}}}],
                          "nets": [{"name": "VCC", "pins": [["C1", "1"], ["C1", "2"]]}]}],
            },
        ),
        RuleDescriptor(
            spec=RuleSpec("bom.rating_review", "bom_margin",
                          "额定参数齐备性复核", "low"),
            fn=_rating_review,
            doc="docs/rules/BOM裕量.md",
            examples={
                "pass": [{"components": [{"ref": "R1", "pins": {"1": {}, "2": {}}}],
                          "part_spec": {"R1": {"power_rating": 0.1}}}],
                "fail": [{"components": [{"ref": "R1", "pins": {"1": {}, "2": {}}}],
                          "part_spec": {}}],
            },
        ),
    ]
