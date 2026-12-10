# -*- coding: utf-8 -*-
"""阶段 3 规则引擎对外接口。"""
from __future__ import annotations

import os
from typing import Any, Optional

from .config import RuleConfig
from .engine import RuleEngine
from .evidence import Evidence
from .finding import Finding
from .registry import RuleContext, RuleDescriptor, RuleSpec
from .selftest import run_selftest
from .modules import all_descriptors

_DEFAULT_CONFIG = os.path.join(os.path.dirname(__file__), "config.yaml")


def build_engine(config_path: Optional[str] = None,
                 part_spec: Optional[dict[str, Any]] = None,
                 command: str = "") -> RuleEngine:
    """构造已注册全部规则的引擎。"""
    config = RuleConfig.load(config_path or _DEFAULT_CONFIG)
    engine = RuleEngine(config=config, part_spec=part_spec, command=command)
    for desc in all_descriptors():
        engine.register(desc)
    return engine


def analyze_board(board: Any, config_path: Optional[str] = None,
                  part_spec: Optional[dict[str, Any]] = None,
                  command: str = "") -> dict[str, Any]:
    """对一张 Board 模型跑规则，返回结构化结论与留痕。"""
    engine = build_engine(config_path, part_spec, command)
    return engine.run_detailed(board)


__all__ = [
    "RuleEngine", "RuleConfig", "Finding", "Evidence", "RuleSpec",
    "RuleDescriptor", "RuleContext", "run_selftest", "all_descriptors",
    "build_engine", "analyze_board",
]
