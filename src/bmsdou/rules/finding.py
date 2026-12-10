# -*- coding: utf-8 -*-
"""阶段 3 规则引擎 · 风险结论（Finding）模型。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .evidence import Evidence

VALID_SEVERITY = ("high", "medium", "low")
# fail-closed：规则未显式声明危害等级时，按最高等级处理。
DEFAULT_SEVERITY = "high"


def normalize_severity(severity: str | None) -> str:
    if not severity:
        return DEFAULT_SEVERITY
    s = str(severity).strip().lower()
    return s if s in VALID_SEVERITY else DEFAULT_SEVERITY


@dataclass
class Finding:
    """一条规则判定出的风险结论。"""

    rule_id: str
    module: str
    type: str
    title: str
    message: str
    severity: str = DEFAULT_SEVERITY
    evidences: list[Evidence] = field(default_factory=list)
    # deterministic：规则可由工程事实直接判定；review：缺额定参数 / 功能定义，
    # 降级为待人工复核，不硬下结论。
    confidence: str = "deterministic"
    # 是否为降级提示（证据不足，只提示复核，不计入确定风险）。
    degraded: bool = False

    def __post_init__(self) -> None:
        self.severity = normalize_severity(self.severity)
        if self.confidence not in ("deterministic", "review"):
            self.confidence = "review"

    def to_dict(self) -> dict[str, Any]:
        return {
            "ruleId": self.rule_id,
            "module": self.module,
            "type": self.type,
            "title": self.title,
            "message": self.message,
            "severity": self.severity,
            "confidence": self.confidence,
            "degraded": self.degraded,
            "evidences": [e.to_dict() for e in self.evidences],
        }
