# -*- coding: utf-8 -*-
"""阶段 2 解析层 · ground-truth manifest 离线解析。

manifest 是阶段 1 建板时由同一份 spec 展开、并做 SHA256 锚定的事实清单。本模块
把它解析成统一的 `Board` 模型，作为：
  * 离线基线（不依赖 CLI 会话即可复核器件 / 网络 / 走线）；
  * 在线回读结果的对照口径（阶段 3 规则引擎评测时比对检出 / 清零）。
"""
from __future__ import annotations

import json
import os
from typing import Any

from ..errors import ProjectCorrupted, ProjectNotFound, ParseFailure
from ..models import Board, Component, Net, NetPin, Pin, Point, Wire


def _pin(num: str, raw: dict[str, Any]) -> Pin:
    return Pin(
        num=str(num),
        name=str(raw.get("name") or num),
        side=str(raw.get("side") or ""),
        x=float(raw.get("x") or 0),
        y=float(raw.get("y") or 0),
        pin_id=str(raw.get("pinId") or ""),
    )


def parse_manifest(path: str) -> Board:
    if not os.path.exists(path):
        raise ProjectNotFound("manifest 文件不存在: %s" % path, {"path": path})
    try:
        with open(path, "r", encoding="utf-8") as f:
            m = json.load(f)
    except json.JSONDecodeError as e:
        raise ProjectCorrupted("manifest 不是合法 JSON: %s" % e, {"path": path})
    if not isinstance(m, dict):
        raise ProjectCorrupted("manifest 顶层不是对象", {"path": path})

    page_size = m.get("page_size") or {}
    components: list[Component] = []
    for c in m.get("components") or []:
        ref = c.get("ref")
        if not ref:
            raise ProjectCorrupted("manifest 器件缺少 ref: %r" % (c,), {"path": path})
        pins = {num: _pin(num, p) for num, p in (c.get("pins") or {}).items()}
        components.append(Component(
            ref=str(ref),
            device_name=str(c.get("deviceName") or ""),
            x=float(c.get("x") or 0),
            y=float(c.get("y") or 0),
            rotation=int(c.get("rotation") or 0),
            mirror=bool(c.get("mirror", False)),
            lcsc=str(c.get("lcsc") or ""),
            primitive_id=str(c.get("primitiveId") or ""),
            library_uuid=str(c.get("libraryUuid") or ""),
            pins=pins,
        ))

    nets: list[Net] = []
    for n in m.get("nets") or []:
        name = n.get("name")
        if not name:
            raise ProjectCorrupted("manifest 网络缺少 name: %r" % (n,), {"path": path})
        nets.append(Net(
            name=str(name),
            style=str(n.get("style") or "wire"),
            pins=[NetPin.from_pair(p) for p in n.get("pins") or []],
            bus_y=(float(n["bus_y"]) if n.get("bus_y") is not None else None),
        ))

    wires: list[Wire] = []
    for w in m.get("wires") or []:
        wires.append(Wire(
            kind=str(w.get("kind") or ""),
            owner=str(w.get("owner") or ""),
            label=(str(w["label"]) if w.get("label") is not None else None),
            line=[Point.from_pair(p) for p in w.get("line") or []],
        ))

    nc = [NetPin.from_pair(p) for p in m.get("no_connect") or []]

    if not components and not nets:
        raise ParseFailure("manifest 解析后器件与网络均为空", {"path": path})

    return Board(
        name=str(m.get("board") or ""),
        schematic=str(m.get("schematic") or ""),
        page=str(m.get("page") or ""),
        page_uuid=str(m.get("page_uuid") or ""),
        page_w=float(page_size.get("width") or 0),
        page_h=float(page_size.get("height") or 0),
        components=components,
        nets=nets,
        wires=wires,
        no_connect=nc,
        verify=m.get("verify") or {},
    )
