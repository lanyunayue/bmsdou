# -*- coding: utf-8 -*-
"""阶段 3 规则引擎 · 通用识别与几何辅助。"""
from __future__ import annotations

import re
from typing import Any, Optional

# 位号前缀 → 器件类别（按嘉立创常见位号约定）。
_PREFIX_CLASS = {
    "R": "resistor", "C": "capacitor", "L": "inductor", "D": "diode",
    "LED": "led", "F": "fuse", "U": "ic", "K": "relay", "J": "connector",
    "Y": "crystal", "Q": "transistor", "B": "buzzer", "Rs": "shunt",
    "OPT": "optocoupler", "PC": "optocoupler",
}


def ref_prefix(ref: str) -> str:
    m = re.match(r"^([A-Za-z]+)", ref or "")
    return m.group(1) if m else ""


def component_class(ref: str, device_name: str = "") -> str:
    """按位号前缀 / 器件名识别器件类别。"""
    prefix = ref_prefix(ref)
    up = (device_name or "").upper()
    if "PC" in prefix or "OPT" in prefix or "PC817" in up or "OPTO" in up:
        return "optocoupler"
    if prefix in _PREFIX_CLASS:
        return _PREFIX_CLASS[prefix]
    if "RELAY" in up:
        return "relay"
    if "CRYSTAL" in up or "XTAL" in up:
        return "crystal"
    return "unknown"


def net_kind(name: str) -> str:
    n = (name or "").upper()
    if n in ("GND", "AGND", "DGND", "PGND", "EARTH"):
        return "gnd"
    if any(k in n for k in ("BAT", "BATT", "PACK", "VBAT", "VCC", "VDD", "VSYS", "VBUS", "+")):
        return "power"
    if any(k in n for k in ("EN", "STB", "STBY", "WAKE", "SHDN", "CONTROL")):
        return "control"
    if "CAN" in n:
        return "can"
    if any(k in n for k in ("SIG", "ADC", "SENSE", "采样", "CURR")):
        return "sense"
    return "signal"


def net_pins(board: Any, net_name: str) -> list[tuple[str, str]]:
    for n in board.nets:
        if n.name == net_name:
            return [(p.ref, p.num) for p in n.pins]
    return []


def comp_net_names(board: Any, ref: str) -> list[str]:
    out: list[str] = []
    for n in board.nets:
        if any(p.ref == ref for p in n.pins):
            out.append(n.name)
    return out


def distance(x1: float, y1: float, x2: float, y2: float) -> float:
    return float(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5)


def component_position(board: Any, ref: str) -> Optional[tuple[float, float]]:
    try:
        c = board.component(ref)
        return c.x, c.y
    except Exception:
        return None
