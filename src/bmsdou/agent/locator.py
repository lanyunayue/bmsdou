# -*- coding: utf-8 -*-
"""阶段 4 · 坐标定位。

把结论的引脚坐标换算成「图页分区 + 人话方位」，让人不用打开图页就知道去哪找。
分区按图页宽高等分成 3 列 × 3 行，列用 A–C、行用 1–3，与 A4/A3 图幅无关。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

COLS = 3
ROWS = 3
COLS_LABEL = "ABCDEFGH"
ROWS_LABEL = "123456789"

COL_HINT = ("左", "中", "右")
ROW_HINT = ("上", "中", "下")


@dataclass
class Location:
    zone: str            # 例如 "B2"
    zoneLabel: str       # 例如 "中-中"
    x: Optional[float]
    y: Optional[float]
    ref: str
    pin: str
    net: str

    def to_dict(self) -> dict[str, Any]:
        out = {"zone": self.zone, "zoneLabel": self.zoneLabel,
               "ref": self.ref, "pin": self.pin}
        if self.net:
            out["net"] = self.net
        if self.x is not None and self.y is not None:
            out["x"] = self.x
            out["y"] = self.y
        return out


def zone_of(x: float, y: float, page_w: float, page_h: float,
            cols: int = COLS, rows: int = ROWS) -> tuple[str, str]:
    """坐标 -> (分区号, 方位描述)。坐标越界时夹到边界，不抛异常。"""
    w = float(page_w) or 1.0
    h = float(page_h) or 1.0
    cx = min(max(float(x), 0.0), w - 0.001)
    cy = min(max(float(y), 0.0), h - 0.001)
    col = min(int(cx / w * cols), cols - 1)
    row = min(int(cy / h * rows), rows - 1)
    zone = "%s%s" % (COLS_LABEL[col], ROWS_LABEL[row])
    label = "%s-%s" % (COL_HINT[min(col, len(COL_HINT) - 1)],
                       ROW_HINT[min(row, len(ROW_HINT) - 1)])
    return zone, label


def locate(board: Any, evidence: Any) -> Location:
    """把一条证据定位到图页分区；缺坐标时退回器件锚点。"""
    x, y = getattr(evidence, "x", None), getattr(evidence, "y", None)
    if x is None or y is None:
        try:
            comp = board.component(evidence.ref)
            x, y = comp.x, comp.y
        except Exception:
            x, y = 0.0, 0.0
    zone, label = zone_of(x, y, getattr(board, "page_w", 0) or 0,
                          getattr(board, "page_h", 0) or 0)
    return Location(zone=zone, zoneLabel=label, x=x, y=y,
                    ref=getattr(evidence, "ref", ""),
                    pin=str(getattr(evidence, "pin", "")),
                    net=getattr(evidence, "net", "") or "")


def zone_histogram(locations: list[Location]) -> dict[str, int]:
    """各分区结论数，用于报告里的「热区」小节。"""
    out: dict[str, int] = {}
    for loc in locations:
        out[loc.zone] = out.get(loc.zone, 0) + 1
    return dict(sorted(out.items()))
