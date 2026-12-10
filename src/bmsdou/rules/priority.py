# -*- coding: utf-8 -*-
"""阶段 3R 规则引擎 · 优先级链（安规底线 > 项目配置 > 默认值）。

安全关键规则（高压隔离整模块及其规则）不可被项目配置关闭或降级：无论关的是
模块开关还是规则开关、降的是规则等级，一律拒绝并留痕，仍按安规底线执行。
其余规则允许项目配置在默认值之上覆盖开关与等级。
"""
from __future__ import annotations

from dataclasses import dataclass

from .config import RuleConfig
from .registry import RuleDescriptor

_SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3}


@dataclass
class Resolution:
    enabled: bool
    severity: str
    blocked: bool = False
    reason: str = ""


def _rank(severity: str) -> int:
    return _SEVERITY_RANK.get(str(severity).lower(), 3)


def resolve(desc: RuleDescriptor, config: RuleConfig) -> Resolution:
    spec = desc.spec
    critical = spec.safety_critical or config.module_safety_critical(spec.module)

    module_off = not config.module_enabled(spec.module)
    rule_off = not config.rule_enabled(spec.rule_id)
    configured = config.rule_severity(spec.rule_id, spec.severity)

    if not critical:
        return Resolution(enabled=not (module_off or rule_off), severity=configured)

    # 安全关键：模块级关闭 / 规则级关闭 / 等级下调，全部拒绝并留痕。
    blocked = False
    if module_off:
        config.reject("安全关键模块 %s 不可被配置关闭，已按安规底线保留"
                      % spec.module)
        blocked = True
    if rule_off:
        config.reject("安全关键规则 %s 不可被配置关闭，已按安规底线保留"
                      % spec.rule_id)
        blocked = True
    if _rank(configured) < _rank(spec.severity):
        config.reject("安全关键规则 %s 不可被配置降级（%s→%s），已按声明等级执行"
                      % (spec.rule_id, configured, spec.severity))
        blocked = True

    return Resolution(enabled=True, severity=spec.severity, blocked=blocked,
                      reason="safety-critical: override rejected" if blocked else "")
