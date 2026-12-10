# -*- coding: utf-8 -*-
"""阶段 3 规则引擎 · 规则注册表与元数据（fail-closed）。

每条规则在注册时声明：所属模块、标题、危害等级、是否安全关键、是否可自动
整改。未声明危害等级按 high 处理；安全关键规则（如高压隔离）不可被项目
配置关闭或降级（见 priority.py）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .finding import DEFAULT_SEVERITY, normalize_severity


@dataclass
class RuleSpec:
    rule_id: str
    module: str
    title: str
    severity: str = DEFAULT_SEVERITY
    safety_critical: bool = False
    auto_fix: bool = False
    declared: bool = True

    def __post_init__(self) -> None:
        self.severity = normalize_severity(self.severity)
        if not self.rule_id or not self.module:
            raise ValueError("规则 rule_id / module 不能为空")

    def to_dict(self) -> dict[str, Any]:
        return {
            "ruleId": self.rule_id,
            "module": self.module,
            "title": self.title,
            "severity": self.severity,
            "safetyCritical": self.safety_critical,
            "autoFix": self.auto_fix,
            "declared": self.declared,
        }


# 规则函数：输入 Board 模型与上下文，返回 Finding 列表。
RuleFn = Callable[[Any, "RuleContext"], list[Any]]  # type: ignore[name-defined]


@dataclass
class RuleDescriptor:
    spec: RuleSpec
    fn: RuleFn
    # 加载期自测正反例向量：{"pass": [board-like fixture], "fail": [...]}
    examples: dict[str, list[Any]] = field(default_factory=dict)
    # 规则机理文档相对路径（docs/rules/...），供报告层引用。
    doc: str = ""

    def to_dict(self) -> dict[str, Any]:
        out = self.spec.to_dict()
        out["doc"] = self.doc
        out["exampleCount"] = {
            "pass": len(self.examples.get("pass", [])),
            "fail": len(self.examples.get("fail", [])),
        }
        return out


class RuleContext:
    """规则执行上下文：阈值配置、可选器件额定参数表、复现命令模板。"""

    def __init__(self, thresholds: Optional[dict[str, Any]] = None,
                 part_spec: Optional[dict[str, Any]] = None,
                 command: str = ""):
        self.thresholds: dict[str, Any] = dict(thresholds or {})
        self.part_spec: dict[str, Any] = dict(part_spec or {})
        self.command: str = command

    def threshold(self, key: str, default: Any) -> Any:
        return self.thresholds.get(key, default)

    def part(self, ref: str) -> dict[str, Any]:
        return self.part_spec.get(ref, {})
