# -*- coding: utf-8 -*-
"""拓扑网表规则：悬空引脚、单端网络、电源/地孤立、位号重复。"""
from __future__ import annotations

from typing import Any

from ..common import net_kind, ref_prefix
from ..evidence import Evidence
from ..finding import Finding
from ..registry import RuleDescriptor, RuleContext, RuleSpec


def _dangling_pins(board: Any, ctx: RuleContext) -> list[Finding]:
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
            findings.append(Finding(
                rule_id="topology.dangling_pin",
                module="topology",
                type="引脚悬空",
                title="器件引脚未接入任何网络",
                message="引脚 %s.%s 既未接线也未标 NC，存在悬空风险。" % (comp.ref, num),
                severity="high",
                evidences=[Evidence.from_pin(board, comp.ref, num,
                                             command=ctx.command)],
            ))
    return findings


def _single_pin_nets(board: Any, ctx: RuleContext) -> list[Finding]:
    if not ctx.threshold("single_pin_net_warn", True):
        return []
    findings: list[Finding] = []
    for n in board.nets:
        if len(n.pins) != 1:
            continue
        ref, num = n.pins[0].ref, n.pins[0].num
        kind = net_kind(n.name)
        severity = "high" if kind in ("power", "gnd") else "medium"
        findings.append(Finding(
            rule_id="topology.single_pin_net",
            module="topology",
            type="单端网络",
            title="网络只连接一个引脚",
            message="网络 %s 仅挂在 %s.%s，未形成连通回路。" % (n.name, ref, num),
            severity=severity,
            evidences=[Evidence.from_pin(board, ref, num, net=n.name,
                                         command=ctx.command)],
        ))
    return findings


def _duplicate_refs(board: Any, ctx: RuleContext) -> list[Finding]:
    seen: dict[str, int] = {}
    for comp in board.components:
        seen[comp.ref] = seen.get(comp.ref, 0) + 1
    findings: list[Finding] = []
    for ref, count in seen.items():
        if count > 1:
            findings.append(Finding(
                rule_id="topology.duplicate_ref",
                module="topology",
                type="位号重复",
                title="存在重复位号",
                message="位号 %s 在图上出现 %d 次，位号必须唯一。" % (ref, count),
                severity="high",
                evidences=[Evidence(ref=ref, command=ctx.command)],
            ))
    return findings


def descriptors() -> list[RuleDescriptor]:
    return [
        RuleDescriptor(
            spec=RuleSpec("topology.dangling_pin", "topology",
                          "悬空引脚检查", "high"),
            fn=_dangling_pins,
            doc="docs/rules/拓扑网表.md",
            examples={
                "pass": [{"components": [{"ref": "U1", "pins": {"1": {}}}],
                          "nets": [{"name": "VCC", "pins": [["U1", "1"]]}],
                          "no_connect": []}],
                "fail": [{"components": [{"ref": "U1", "pins": {"1": {}, "2": {}}}],
                          "nets": [{"name": "VCC", "pins": [["U1", "1"]]}],
                          "no_connect": []}],
            },
        ),
        RuleDescriptor(
            spec=RuleSpec("topology.single_pin_net", "topology",
                          "单端网络检查", "medium"),
            fn=_single_pin_nets,
            doc="docs/rules/拓扑网表.md",
            examples={
                "pass": [{"components": [{"ref": "R1", "pins": {"1": {}, "2": {}}}],
                          "nets": [{"name": "N1", "pins": [["R1", "1"], ["R1", "2"]]}]}],
                "fail": [{"components": [{"ref": "R1", "pins": {"1": {}, "2": {}}}],
                          "nets": [{"name": "N1", "pins": [["R1", "1"]]}]}],
            },
        ),
        RuleDescriptor(
            spec=RuleSpec("topology.duplicate_ref", "topology",
                          "位号唯一性检查", "high"),
            fn=_duplicate_refs,
            doc="docs/rules/拓扑网表.md",
            examples={
                "pass": [{"components": [{"ref": "R1"}, {"ref": "R2"}]}],
                "fail": [{"components": [{"ref": "R1"}, {"ref": "R1"}]}],
            },
        ),
    ]
