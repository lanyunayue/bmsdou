# -*- coding: utf-8 -*-
"""阶段 3 规则引擎 · 编排入口。

规则引擎只做确定性计算：按模块 / 规则开关与优先级链过滤，调用各规则函数，
汇总 Finding。LLM 调度层（阶段 4）只选用规则结论与组织报告，不替代规则判定。
"""
from __future__ import annotations

from typing import Any, Optional

from .config import RuleConfig
from .finding import Finding
from .priority import resolve
from .registry import RuleContext, RuleDescriptor


class RuleEngine:
    def __init__(self, config: Optional[RuleConfig] = None,
                 part_spec: Optional[dict[str, Any]] = None,
                 command: str = ""):
        self.config: RuleConfig = config or RuleConfig()
        self._rules: list[RuleDescriptor] = []
        self.ctx = RuleContext(
            thresholds=self.config.thresholds,
            part_spec=part_spec,
            command=command,
        )

    def register(self, desc: RuleDescriptor) -> None:
        if any(d.spec.rule_id == desc.spec.rule_id for d in self._rules):
            raise ValueError("规则重复注册: %s" % desc.spec.rule_id)
        self._rules.append(desc)

    def descriptors(self) -> list[RuleDescriptor]:
        return list(self._rules)

    def select(self, descriptors: list[RuleDescriptor]) -> None:
        """按调度结果裁剪执行队列（阶段 4 调度层使用）。

        只影响本次执行哪些规则，不改规则内容、不改配置、不改优先级链。
        """
        known = {d.spec.rule_id for d in self._rules}
        unknown = [d.spec.rule_id for d in descriptors if d.spec.rule_id not in known]
        if unknown:
            raise ValueError("调度结果含未注册规则: %s" % unknown)
        self._rules = list(descriptors)

    def run(self, board: Any) -> list[Finding]:
        findings: list[Finding] = []
        board_name = getattr(board, "name", "") or "<board>"
        for desc in self._rules:
            resolution = resolve(desc, self.config)
            if not resolution.enabled:
                continue
            produced = desc.fn(board, self.ctx)
            for finding in produced:
                for ev in finding.evidences:
                    if not ev.command or "{rule}" in ev.command:
                        ev.command = self.ctx.command.format(board=board_name,
                                                             rule=finding.rule_id)
            findings.extend(produced)
        return findings

    def run_detailed(self, board: Any) -> dict[str, Any]:
        findings = self.run(board)
        return {
            "findings": [f.to_dict() for f in findings],
            "rejected_overrides": list(self.config.rejected_overrides),
            "rule_count": len(self._rules),
        }
