# -*- coding: utf-8 -*-
"""阶段 4 · Agent 层对外接口（调度 + 定位 + 聚类 + 报告）。"""
from __future__ import annotations

from .grouper import Cluster, group
from .locator import Location, locate, zone_histogram, zone_of
from .planner import REQUIREMENTS, Plan, PlanStep, build_plan
from .profile import BoardProfile, build_profile
from .review import LocatedFinding, ReviewResult, build_review, review_manifest
from .llm import (
    PROVIDERS, SYSTEM_PROMPT, ModelResult, ProviderError, has_credentials,
    call_model, explain_findings, probe_matrix,
)

__all__ = [
    "BoardProfile", "build_profile", "Plan", "PlanStep", "build_plan",
    "REQUIREMENTS", "Location", "locate", "zone_of", "zone_histogram",
    "Cluster", "group", "ReviewResult", "LocatedFinding", "build_review",
    "review_manifest",
    "PROVIDERS", "SYSTEM_PROMPT", "ModelResult", "ProviderError",
    "has_credentials", "call_model", "explain_findings", "probe_matrix",
]
