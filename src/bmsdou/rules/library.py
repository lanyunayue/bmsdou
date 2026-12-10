# -*- coding: utf-8 -*-
"""阶段 3R 规则引擎 · 器件库。

按器件型号登记额定参数（耐压 / 功率 / 供电范围 / 压降等）与类别，规则只读库，
不引用具体位号。型号匹配优先精确，其次去掉「[厂商] -」前缀与「_C序号」后缀。
"""
from __future__ import annotations

import os
import re
from typing import Any, Optional

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None

_DATA = os.path.join(os.path.dirname(__file__), "data", "parts.yaml")
_SUFFIX = re.compile(r"_C\d+$")
_VENDOR = re.compile(r"^\[[^\]]+\]-")


def canonical(name: str) -> str:
    s = (name or "").strip()
    s = _VENDOR.sub("", s)
    s = _SUFFIX.sub("", s)
    return s


class PartLibrary:
    """器件型号 → 电气属性表。"""

    def __init__(self, path: Optional[str] = None):
        self._parts: dict[str, dict[str, Any]] = {}
        target = path or _DATA
        if yaml is None or not os.path.exists(target):
            return
        with open(target, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
        for key, value in (raw.get("parts") or {}).items():
            self._parts[str(key)] = dict(value or {})

    def spec(self, device_name: str) -> dict[str, Any]:
        name = canonical(device_name)
        return self._parts.get(name) or self._parts.get(device_name) or {}

    def known(self, device_name: str) -> bool:
        return bool(self.spec(device_name))

    def class_of(self, device_name: str, ref: str = "") -> str:
        """器件类别：库优先，其次位号前缀兜底。"""
        spec = self.spec(device_name)
        if spec.get("class"):
            return str(spec["class"])
        return _prefix_class(ref)

    def get(self, device_name: str, key: str, default: Any = None) -> Any:
        return self.spec(device_name).get(key, default)

    def models(self, cls: str = "") -> list[str]:
        """列出库内型号（可按类别过滤），供整改建议挑选替代型号。"""
        out = []
        for name, spec in self._parts.items():
            if cls and str(spec.get("class") or "") != cls:
                continue
            out.append(name)
        return sorted(out)


_PREFIX = {
    "R": "resistor", "C": "capacitor", "L": "inductor", "D": "diode",
    "LED": "led", "F": "pptc", "U": "ic", "K": "relay", "J": "connector",
    "Y": "crystal", "Q": "mosfet", "B": "buzzer", "Rs": "shunt",
}


def _prefix_class(ref: str) -> str:
    m = re.match(r"^([A-Za-z]+)", ref or "")
    prefix = m.group(1) if m else ""
    return _PREFIX.get(prefix, "unknown")


_DEFAULT = PartLibrary()


def default_library() -> PartLibrary:
    return _DEFAULT
