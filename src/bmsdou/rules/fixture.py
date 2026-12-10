# -*- coding: utf-8 -*-
"""规则自测 / 单测用的 Board 构造器（从轻量 fixture 字典生成模型）。"""
from __future__ import annotations

from typing import Any

from ..models import Board, Component, Net, NetPin, Pin


def _pin(num: str, raw: dict[str, Any]) -> Pin:
    return Pin(
        num=str(num),
        name=str(raw.get("name") or num),
        side=str(raw.get("side") or ""),
        x=float(raw.get("x") or 0),
        y=float(raw.get("y") or 0),
        pin_id=str(raw.get("pinId") or ""),
    )


def build_board(fixture: dict[str, Any]) -> Board:
    components: list[Component] = []
    for c in fixture.get("components") or []:
        pins = {num: _pin(num, p) for num, p in (c.get("pins") or {}).items()}
        components.append(Component(
            ref=str(c["ref"]),
            device_name=str(c.get("deviceName") or ""),
            x=float(c.get("x") or 0),
            y=float(c.get("y") or 0),
            rotation=int(c.get("rotation") or 0),
            mirror=bool(c.get("mirror", False)),
            lcsc=str(c.get("lcsc") or ""),
            pins=pins,
        ))
    nets: list[Net] = []
    for n in fixture.get("nets") or []:
        nets.append(Net(
            name=str(n["name"]),
            style=str(n.get("style") or "wire"),
            pins=[NetPin.from_pair(p) for p in n.get("pins") or []],
        ))
    nc = [NetPin.from_pair(p) for p in fixture.get("no_connect") or []]
    return Board(
        name=str(fixture.get("name") or "fixture"),
        schematic="", page="", page_uuid="",
        page_w=float(fixture.get("page_w") or 1170),
        page_h=float(fixture.get("page_h") or 825),
        components=components,
        nets=nets,
        wires=[],
        no_connect=nc,
    )
