# -*- coding: utf-8 -*-
"""阶段 3 规则引擎 · 阈值与开关配置（YAML，零强依赖时退回内置默认）。

配置分三层：模块开关 / 规则开关 / 阈值。安全关键规则的关闭与降级由优先级链
拦截（见 priority.py），拦截到的越权尝试记入 rejected_overrides 留痕。
"""
from __future__ import annotations

import os
from typing import Any, Optional

from ..errors import BmsdouError

try:  # PyYAML 为阶段 3 唯一运行依赖；缺失时退回内置默认配置。
    import yaml  # type: ignore
    _HAS_YAML = True
except ImportError:  # pragma: no cover - 环境无 PyYAML 的降级路径
    yaml = None
    _HAS_YAML = False


class RuleConfigError(BmsdouError):
    """规则配置文件损坏或结构非法。"""

    code = "RULE_CONFIG_ERROR"


# 内置默认阈值（与 config.yaml 保持一致，配置文件缺失时兜底）。
DEFAULTS: dict[str, Any] = {
    "thresholds": {
        "vbat_max": 14.6,
        "cap_derating_ratio": 0.8,
        "resistor_derate_ratio": 0.5,
        "tvs_max_ratio": 1.5,
        "relay_pickup_ratio": 0.75,
        "hv_threshold_v": 12.0,
        "can_term_ohm": 120,
        "can_term_tolerance": 0.05,
        "divider_max_quiescent_ma": 1.0,
        "ldo_max_dropout": 5.0,
        "single_pin_net_warn": True,
    },
    "modules": {
        "bom_margin": {"enabled": True, "safety_critical": False},
        "topology": {"enabled": True, "safety_critical": False},
        "hv_isolation": {"enabled": True, "safety_critical": True},
        "layout_si": {"enabled": True, "safety_critical": False},
        "low_power": {"enabled": True, "safety_critical": False},
    },
    "rules": {},
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


class RuleConfig:
    def __init__(self, raw: Optional[dict[str, Any]] = None):
        data = _deep_merge(DEFAULTS, raw or {})
        self.modules: dict[str, dict[str, Any]] = dict(data["modules"])
        self.rules: dict[str, dict[str, Any]] = dict(data["rules"])
        self.thresholds: dict[str, Any] = dict(data["thresholds"])
        # 被优先级链拒绝的越权配置尝试（留痕）。
        self.rejected_overrides: list[str] = []

    @classmethod
    def load(cls, path: Optional[str] = None) -> "RuleConfig":
        if not path or not os.path.exists(path):
            return cls()
        if not _HAS_YAML:
            return cls()
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = yaml.safe_load(f)
        except Exception as e:  # YAML 解析失败 → 配置损坏，不静默吞掉
            raise RuleConfigError("规则配置解析失败: %s" % e, {"path": path})
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            raise RuleConfigError("规则配置顶层必须是对象", {"path": path})
        return cls(raw)

    def module_enabled(self, module: str) -> bool:
        return bool(self.modules.get(module, {}).get("enabled", True))

    def module_safety_critical(self, module: str) -> bool:
        return bool(self.modules.get(module, {}).get("safety_critical", False))

    def rule_enabled(self, rule_id: str) -> bool:
        return bool(self.rules.get(rule_id, {}).get("enabled", True))

    def rule_severity(self, rule_id: str, declared: str) -> str:
        return str(self.rules.get(rule_id, {}).get("severity", declared))

    def threshold(self, key: str, default: Any) -> Any:
        return self.thresholds.get(key, default)

    def reject(self, message: str) -> None:
        self.rejected_overrides.append(message)
