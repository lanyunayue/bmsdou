# -*- coding: utf-8 -*-
"""阶段 3 规则引擎 · 证据对象模型。

每条风险结论必须携带可人工回放的证据对象：器件位号 / 引脚 / 网络名 / 坐标 /
数值与复现命令。评审或工程师可凭证据回到网表与坐标逐条复核，规则不许只给
一句结论（证据契约口径，对应验收表 #2 反幻觉架构）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Evidence:
    """单条证据：结论落到的器件引脚 / 网络 / 坐标 / 数值。"""

    ref: str = ""
    pin: str = ""
    net: str = ""
    x: Optional[float] = None
    y: Optional[float] = None
    side: str = ""
    value: str = ""
    command: str = ""

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.ref:
            out["ref"] = self.ref
        if self.pin:
            out["pin"] = self.pin
        if self.net:
            out["net"] = self.net
        if self.x is not None:
            out["x"] = self.x
        if self.y is not None:
            out["y"] = self.y
        if self.side:
            out["side"] = self.side
        if self.value:
            out["value"] = self.value
        if self.command:
            out["command"] = self.command
        return out

    @staticmethod
    def from_pin(board: Any, ref: str, num: str, value: str = "",
                 command: str = "", net: str = "") -> "Evidence":
        """从 Board 模型取一个引脚的证据（坐标 / 网络由模型回填）。"""
        net = net or (board.pin_owner(ref, num) if board is not None else None)
        x: Optional[float] = None
        y: Optional[float] = None
        side = ""
        try:
            comp = board.component(ref)
            pin = comp.pins.get(str(num))
            if pin is not None:
                x, y, side = pin.x, pin.y, pin.side
            else:
                x, y, side = comp.x, comp.y, ""
        except Exception:
            comp = None
        return Evidence(ref=ref, pin=str(num), net=net or "", x=x, y=y,
                        side=side, value=value, command=command)
