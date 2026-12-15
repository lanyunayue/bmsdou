# -*- coding: utf-8 -*-
"""阶段 2 解析层 · 结构化数据模型（schema）。

解析层从工程（在线 CLI 回读 / 离线 .eprj3 与 manifest）取出的事实，统一收敛到
本模块的 dataclass；规则引擎与报告层只认这些模型，不直接碰 CLI 信封或文件原文。

坐标单位沿用工程口径（10mil 网格坐标）；模型只做字段级轻量校验，几何与连通性
判定留给阶段 3 规则引擎。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .errors import ParseFailure

VALID_SIDES = ("left", "right", "top", "bottom")


def _num(value: Any, what: str) -> float:
    if value is None:
        raise ParseFailure("缺少坐标字段: %s" % what)
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ParseFailure("坐标不是数值: %s=%r" % (what, value))


@dataclass
class Point:
    """图页坐标点。"""

    x: float
    y: float

    @classmethod
    def from_pair(cls, pair: Any) -> "Point":
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ParseFailure("线段端点必须是 [x, y]: %r" % (pair,))
        return cls(_num(pair[0], "x"), _num(pair[1], "y"))

    def as_pair(self) -> list[float]:
        return [self.x, self.y]


@dataclass
class Pin:
    """器件引脚（标号）。"""

    num: str
    name: str
    side: str
    x: float
    y: float
    pin_id: str = ""

    def __post_init__(self) -> None:
        if self.side and self.side not in VALID_SIDES:
            raise ParseFailure("引脚 %s.%s 朝向非法: %r" % ("?", self.num, self.side))

    def to_dict(self) -> dict[str, Any]:
        return {"num": self.num, "name": self.name, "side": self.side,
                "x": self.x, "y": self.y, "pinId": self.pin_id}


@dataclass
class Component:
    """原理图器件实例。"""

    ref: str
    device_name: str
    x: float
    y: float
    rotation: int = 0
    mirror: bool = False
    lcsc: str = ""
    primitive_id: str = ""
    library_uuid: str = ""
    pins: dict[str, Pin] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.ref:
            raise ParseFailure("器件缺少位号 ref")
        for num, pin in self.pins.items():
            if not isinstance(pin, Pin):
                raise ParseFailure("器件 %s 引脚 %s 不是 Pin 模型" % (self.ref, num))

    def to_dict(self) -> dict[str, Any]:
        return {
            "ref": self.ref, "deviceName": self.device_name, "lcsc": self.lcsc,
            "x": self.x, "y": self.y, "rotation": self.rotation, "mirror": self.mirror,
            "primitiveId": self.primitive_id, "libraryUuid": self.library_uuid,
            "pins": {k: v.to_dict() for k, v in self.pins.items()},
        }


@dataclass
class NetPin:
    """网络上的一个引脚连接点。"""

    ref: str
    num: str

    @classmethod
    def from_pair(cls, pair: Any) -> "NetPin":
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ParseFailure("网络引脚必须是 [ref, num]: %r" % (pair,))
        return cls(str(pair[0]), str(pair[1]))

    def as_pair(self) -> list[str]:
        return [self.ref, self.num]


@dataclass
class Net:
    """网络（同名电气连通集）。"""

    name: str
    style: str = "wire"
    pins: list[NetPin] = field(default_factory=list)
    bus_y: Optional[float] = None

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "style": self.style,
                "pins": [p.as_pair() for p in self.pins], "bus_y": self.bus_y}


@dataclass
class Wire:
    """导线组（折线）。"""

    kind: str
    owner: str
    label: Optional[str] = None
    line: list[Point] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "owner": self.owner, "label": self.label,
                "line": [p.as_pair() for p in self.line]}


@dataclass
class Board:
    """一张原理图图页解析后的完整事实集。"""

    name: str
    schematic: str
    page: str
    page_uuid: str
    page_w: float
    page_h: float
    components: list[Component] = field(default_factory=list)
    nets: list[Net] = field(default_factory=list)
    wires: list[Wire] = field(default_factory=list)
    no_connect: list[NetPin] = field(default_factory=list)
    verify: dict[str, Any] = field(default_factory=dict)

    # ---- 索引查询 ----
    def component(self, ref: str) -> Component:
        for c in self.components:
            if c.ref == ref:
                return c
        raise ParseFailure("找不到器件 %s" % ref)

    def find_component(self, ref: str) -> Optional[Component]:
        """按位号查器件，查不到返回 None（跨页网表会引用不在本页的器件）。

        多页原理图回读的是单页：网表里会出现别页器件的位号。规则层遍历网表
        时必须用本方法判空跳过，不能假定每个位号都在本页器件清单里。
        """
        for c in self.components:
            if c.ref == ref:
                return c
        return None

    def net(self, name: str) -> Net:
        for n in self.nets:
            if n.name == name:
                return n
        raise ParseFailure("找不到网络 %s" % name)

    def component_refs(self) -> list[str]:
        return [c.ref for c in self.components]

    def net_names(self) -> list[str]:
        return [n.name for n in self.nets]

    def pin_owner(self, ref: str, num: str) -> Optional[str]:
        """返回引脚所属网络名；未接线（含 NC）返回 None。"""
        for n in self.nets:
            for p in n.pins:
                if p.ref == ref and p.num == str(num):
                    return n.name
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name, "schematic": self.schematic, "page": self.page,
            "pageUuid": self.page_uuid,
            "pageSize": {"width": self.page_w, "height": self.page_h, "unit": "10mil"},
            "components": [c.to_dict() for c in self.components],
            "nets": [n.to_dict() for n in self.nets],
            "wires": [w.to_dict() for w in self.wires],
            "noConnect": [p.as_pair() for p in self.no_connect],
            "verify": self.verify,
        }
