# -*- coding: utf-8 -*-
"""阶段 3 规则引擎 · 优先级链（安规底线 > 项目配置 > 默认值）。

安全关键规则（高压隔离等）不可被项目配置关闭或降级；配置尝试越权时拒绝并
留痕，仍按安规底线执行。其余规则允许项目配置在默认值之上覆盖。
"""
from __future__ import annotations

from dataclasses import dataclass

from .config import RuleConfig
from .registry import RuleDescriptor

# 等级排序，数字越大越严重；下调即降级。
_SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3}


@dataclass
class Resolution:
    enabled: bool
    severity: str
    blocked: bool = False
    reason: str = ""


def resolve(desc: RuleDescriptor, config: RuleConfig) -> Resolution:
    spec = desc.spec
    module_critical = config.module_safety_critical(spec.module)
    critical = spec.safety_critical or module_critical

    # 项目配置意图
    cfg_enabled = config.rule_enabled(spec.rule_id)
    cfg_severity = config.rule_severity(spec.rule_id, spec.severity)

    if not critical:
        return Resolution(enabled=cfg_enabled, severity=cfg_severity)

    # 安全关键：关闭 / 降级均被安规底线拒绝。
    if cfg_enabled is False:
        config.reject("安全关键规则 %s 不可被配置关闭，已按安规底线保留" % spec.rule_id)
        return Resolution(enabled=True, severity=spec.severity, blocked=True,
                         reason="safety-critical: close rejected")

    if _SEVERITY_RANK.get(cfg_severity, 3) < _SEVERITY_RANK.get(spec.severity, 3):
        config.reject("安全关键规则 %s 不可被配置降级（%s→%s），已按声明等级执行"
                      % (spec.rule_id, cfg_severity, spec.severity))
        return Resolution(enabled=True, severity=spec.severity, blocked=True,
                          reason="safety-critical: downgrade rejected")

    return Resolution(enabled=True, severity=spec.severity)
