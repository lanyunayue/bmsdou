# -*- coding: utf-8 -*-
"""阶段 3R 规则引擎 · 电路拓扑分析辅助。

只做规则需要的轻量静态分析：网络电位推断、电阻串联支路追踪、去耦电容归属、
引脚 / 网络查询。不做完整电路仿真，推断不出来的节点一律返回 None，由规则
降级为「不判定」，不猜值。
"""
from __future__ import annotations

from typing import Any, Optional

from .library import PartLibrary

GROUND_NAMES = {"GND", "AGND", "DGND", "PGND", "EARTH", "GNDA", "GNDD"}


# ---------------------------------------------------------------- 基础查询
def pins_of(board: Any, ref: str) -> dict[str, str]:
    """位号 -> {引脚号: 引脚名}。"""
    try:
        comp = board.component(ref)
    except Exception:
        return {}
    return {str(num): pin.name for num, pin in comp.pins.items()}


def pin_net(board: Any, ref: str, num: str) -> str:
    return board.pin_owner(ref, num) or ""


def pin_nets(board: Any, ref: str) -> dict[str, str]:
    return {num: pin_net(board, ref, num) for num in pins_of(board, ref)}


def net_pins(board: Any, net: str) -> list[tuple[str, str]]:
    for n in board.nets:
        if n.name == net:
            return [(p.ref, str(p.num)) for p in n.pins]
    return []


def devices_on(board: Any, net: str) -> list[str]:
    return sorted({ref for ref, _ in net_pins(board, net)})


def is_ground(net: str) -> bool:
    up = (net or "").upper()
    return up in GROUND_NAMES or up.endswith("GND")


def is_system_ground(net: str) -> bool:
    """系统地（非独立采样地）：GND / AGND 之类，不含 SHUNT_GND 等专用地。"""
    up = (net or "").upper()
    return up in GROUND_NAMES or (up.startswith("GND") and up[3:].isdigit())


def is_hv_net(net: str) -> bool:
    up = (net or "").upper()
    return any(k in up for k in ("BAT", "PACK", "VBAT", "HV", "VIN", "VSYS"))


# ---------------------------------------------------------------- 电位推断
def rail_voltage(net: str, ctx: Any) -> Optional[float]:
    """已知电源 / 地网络的电位；推断不出返回 None。"""
    up = (net or "").upper()
    if is_ground(up):
        return 0.0
    if is_hv_net(up):
        if up.endswith("-"):
            return 0.0
        return float(ctx.threshold("vbat_max", 14.6))
    if "3V3" in up or up in ("VDD", "VDDA", "VDD33", "VCC33"):
        return 3.3
    if "5V" in up or "VBUS" in up:
        return 5.0
    return None


def _resistors_on(board: Any, net: str, lib: PartLibrary) -> list[tuple[str, str, float]]:
    """网络上的电阻：(位号, 另一端网络, 阻值)。"""
    out: list[tuple[str, str, float]] = []
    for ref, num in net_pins(board, net):
        comp = board.find_component(ref)
        if comp is None:          # 跨页器件：不在本页器件清单里，跳过
            continue
        if lib.class_of(comp.device_name, ref) not in ("resistor",):
            continue
        resistance = float(lib.get(comp.device_name, "resistance", 0.0) or 0.0)
        others = [n for k, n in pin_nets(board, ref).items() if n != net]
        out.append((ref, others[0] if others else "", resistance))
    return out


def resolve_voltage(board: Any, net: str, ctx: Any, lib: PartLibrary,
                    depth: int = 0) -> Optional[float]:
    """节点电位：已知电源直接取；两个电阻分压节点按分压公式递归求解。"""
    if not net:
        return None
    known = rail_voltage(net, ctx)
    if known is not None:
        return known
    if depth > 4:
        return None
    res = _resistors_on(board, net, lib)
    if len(res) != 2:
        return None
    (_, n1, r1), (_, n2, r2) = res
    if r1 <= 0 or r2 <= 0:
        return None
    v1 = resolve_voltage(board, n1, ctx, lib, depth + 1)
    v2 = resolve_voltage(board, n2, ctx, lib, depth + 1)
    if v1 is None or v2 is None:
        return None
    return (v1 * r2 + v2 * r1) / (r1 + r2)


# ---------------------------------------------------------------- 串联支路
class Branch:
    """从某个电源网络出发的纯电阻串联支路。"""

    def __init__(self, source_v: float, end_v: float, refs: list[str],
                 rtotal: float, led_vf: Optional[float] = None):
        self.source_v = source_v
        self.end_v = end_v
        self.refs = refs
        self.rtotal = rtotal
        self.led_vf = led_vf

    def current(self) -> float:
        drop = abs(self.source_v - self.end_v) - (self.led_vf or 0.0)
        if self.rtotal <= 0 or drop <= 0:
            return 0.0
        return drop / self.rtotal

    def voltage_across(self, ref: str, lib: PartLibrary, board: Any) -> float:
        resistance = 0.0
        try:
            comp = board.component(ref)
            resistance = float(lib.get(comp.device_name, "resistance", 0.0) or 0.0)
        except Exception:
            return 0.0
        return self.current() * resistance


def _series_led(board: Any, net: str, lib: PartLibrary,
                exclude: set[str]) -> Optional[tuple[str, float, str]]:
    """网络上是否有串在支路里的 LED / 二极管：(位号, Vf, 另一端网络)。"""
    for ref, _ in net_pins(board, net):
        if ref in exclude:
            continue
        comp = board.find_component(ref)
        if comp is None:
            continue
        if lib.class_of(comp.device_name, ref) not in ("led", "diode"):
            continue
        vf = float(lib.get(comp.device_name, "vf", 0.0) or 0.0)
        others = [n for k, n in pin_nets(board, ref).items() if n != net]
        if others:
            return ref, vf, others[0]
    return None


def trace_series(board: Any, start_net: str, lib: PartLibrary, ctx: Any,
                 first_ref: Optional[str] = None) -> Optional[Branch]:
    """从 start_net 出发沿纯电阻串联走到地 / 另一电源。

    遇晶体管、IC 等非电阻器件即中断（表示支路受控或未知），返回 None。
    """
    source_v = rail_voltage(start_net, ctx)
    if source_v is None:
        return None

    refs: list[str] = []
    rtotal = 0.0
    cursor = start_net
    visited: set[str] = {start_net}
    led_vf: Optional[float] = None

    if first_ref is not None:
        comp = board.find_component(first_ref)
        if comp is None:
            return None
        resistance = float(lib.get(comp.device_name, "resistance", 0.0) or 0.0)
        others = [n for k, n in pin_nets(board, first_ref).items() if n == cursor]
        target = [n for k, n in pin_nets(board, first_ref).items() if n != cursor]
        if not target or not others:
            return None
        refs.append(first_ref)
        rtotal += resistance
        cursor = target[0]

    for _ in range(12):
        if cursor in visited:
            return None
        visited.add(cursor)

        end_v = rail_voltage(cursor, ctx)
        if end_v is not None:
            return Branch(source_v, end_v, refs, rtotal, led_vf)

        led = _series_led(board, cursor, lib, set(refs))
        if led is not None:
            led_ref, vf, other = led
            led_vf = vf
            end_v = rail_voltage(other, ctx)
            if end_v is None:
                return None
            return Branch(source_v, end_v, refs, rtotal, led_vf)

        res = [(r, n, value) for r, n, value in _resistors_on(board, cursor, lib)
               if r not in refs]
        if len(res) != 1:
            return None
        ref, nxt, resistance = res[0]
        refs.append(ref)
        rtotal += resistance
        cursor = nxt

    return None


def decoupling_caps(board: Any, net: str, lib: PartLibrary) -> list[str]:
    """挂在 net 与地之间的电容（去耦电容）。"""
    out: list[str] = []
    for ref, _ in net_pins(board, net):
        comp = board.find_component(ref)
        if comp is None:
            continue
        if lib.class_of(comp.device_name, ref) != "capacitor":
            continue
        nets = [n for n in pin_nets(board, ref).values() if n]
        if net in nets and any(is_ground(n) for n in nets if n != net):
            out.append(ref)
    return sorted(set(out))
