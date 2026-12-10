# -*- coding: utf-8 -*-
"""阶段 4 · 板级画像（BoardProfile）。

调度器要先知道「这块板是什么」，才能决定哪些规则有意义。画像只做统计与
事实采集，不下任何风险判断；所有字段都可由 Board 模型直接算出，可复算。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..rules.circuit import (
    is_hv_net, is_system_ground, rail_voltage,
)

# 器件类别 -> 画像标签
CLASS_TAGS = {
    "resistor": "resistor", "capacitor": "capacitor", "inductor": "inductor",
    "led": "led", "diode": "diode", "tvs": "tvs", "pptc": "pptc",
    "relay": "relay", "ic": "ic", "mcu": "mcu", "opamp": "opamp",
    "driver": "driver", "optocoupler": "opto", "crystal": "crystal",
    "ldo": "ldo", "dcdc": "dcdc", "mosfet": "mosfet", "connector": "connector",
    "shunt": "shunt",
}


@dataclass
class BoardProfile:
    """一块板的可复算画像。"""

    name: str
    component_count: int
    net_count: int
    pin_count: int
    no_connect_count: int
    page_w: float
    page_h: float
    classes: dict[str, int] = field(default_factory=dict)
    tags: set[str] = field(default_factory=set)
    rails: dict[str, float] = field(default_factory=dict)
    net_families: dict[str, int] = field(default_factory=dict)
    isolated_grounds: list[str] = field(default_factory=list)

    def has(self, tag: str) -> bool:
        return tag in self.tags

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "componentCount": self.component_count,
            "netCount": self.net_count,
            "pinCount": self.pin_count,
            "noConnectCount": self.no_connect_count,
            "page": {"width": self.page_w, "height": self.page_h},
            "classes": dict(sorted(self.classes.items())),
            "tags": sorted(self.tags),
            "rails": {k: round(v, 2) for k, v in sorted(self.rails.items())},
            "netFamilies": dict(sorted(self.net_families.items())),
            "isolatedGrounds": list(self.isolated_grounds),
        }


def _family(net: str) -> str:
    """网络命名族：把数字尾巴去掉，便于统计（VSENSE_1 / VSENSE_2 -> VSENSE）。"""
    up = (net or "").upper().strip()
    out = []
    for ch in up:
        if ch.isdigit():
            break
        out.append(ch)
    return "".join(out).strip("_+-") or up


def build_profile(board: Any, ctx: Any) -> BoardProfile:
    classes: dict[str, int] = {}
    for comp in board.components:
        cls = ctx.lib.class_of(comp.device_name, comp.ref)
        classes[cls] = classes.get(cls, 0) + 1

    tags = {tag for cls, tag in CLASS_TAGS.items() if classes.get(cls)}
    rails: dict[str, float] = {}
    families: dict[str, int] = {}
    isolated: list[str] = []
    for net in board.nets:
        families[_family(net.name)] = families.get(_family(net.name), 0) + 1
        v = rail_voltage(net.name, ctx)
        if v is not None and v > 0:
            rails[net.name] = v
        if net.name.upper().endswith("GND") and not is_system_ground(net.name):
            isolated.append(net.name)

    hv_limit = float(ctx.threshold("hv_threshold_v", 12.0))
    if any(v >= hv_limit for v in rails.values()) or any(
            is_hv_net(n.name) for n in board.nets):
        tags.add("hv")
    if {"CANH", "CANL"} & {n.name.upper() for n in board.nets}:
        tags.add("can")
    if isolated:
        tags.add("split_ground")
    if any(classes.get(k) for k in ("ldo", "dcdc")):
        tags.add("power_supply")

    pin_count = sum(len(c.pins) for c in board.components)
    return BoardProfile(
        name=getattr(board, "name", "") or "<board>",
        component_count=len(board.components),
        net_count=len(board.nets),
        pin_count=pin_count,
        no_connect_count=len(getattr(board, "no_connect", []) or []),
        page_w=float(getattr(board, "page_w", 0) or 0),
        page_h=float(getattr(board, "page_h", 0) or 0),
        classes=classes, tags=tags, rails=rails,
        net_families=families, isolated_grounds=sorted(isolated),
    )
