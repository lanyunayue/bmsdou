# -*- coding: utf-8 -*-
"""阶段 4 · 审查编排（Agent 层主流程）。

链路固定为五步，每一步都留痕，评审可以逐步对照：
  1. 画像  —— 这块板有什么（器件类别、电源轨、网络族、独立地）
  2. 调度  —— 哪些规则该跑、哪些不跑及理由（调度日志）
  3. 判定  —— 只跑调度选中的规则，规则本身不做任何修改
  4. 定位  —— 每条结论落到图页分区与人话方位
  5. 聚类  —— 同处多后果合并成风险簇，簇取最高等级

本层不下新结论、不改规则判据，只做选择、组织与呈现。LLM 若接入只读这里的结构化
结果，不允许绕过证据直接编结论。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from ..rules.config import RuleConfig
from ..rules.engine import RuleEngine
from ..rules.finding import Finding
from ..rules.modules import all_descriptors
from ..rules.registry import RuleContext
from ..rules.waiver import apply_waivers, load_waivers
from .grouper import Cluster, group
from .locator import Location, locate, zone_histogram
from .planner import Plan, build_plan
from .profile import BoardProfile, build_profile

SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1}


@dataclass
class LocatedFinding:
    finding: Finding
    location: Location
    waiver: Optional[Any] = None

    @property
    def waived(self) -> bool:
        return self.waiver is not None

    def to_dict(self) -> dict[str, Any]:
        out = self.finding.to_dict()
        out["location"] = self.location.to_dict()
        if self.waiver is not None:
            out["waiver"] = self.waiver.to_dict()
        return out


@dataclass
class ReviewResult:
    profile: BoardProfile
    plan: Plan
    located: list[LocatedFinding] = field(default_factory=list)
    clusters: list[Cluster] = field(default_factory=list)
    rejected_overrides: list[str] = field(default_factory=list)
    zone_histogram: dict[str, int] = field(default_factory=dict)
    waivers: list[Any] = field(default_factory=list)          # 本次生效的豁免
    waiverRejected: list[str] = field(default_factory=list)   # 越权/无效豁免
    waiverWarnings: list[str] = field(default_factory=list)   # 过期等提示

    # ---- 统计 ----
    def count(self, severity: str) -> int:
        return sum(1 for item in self.located
                   if item.finding.severity == severity)

    def module_counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for item in self.located:
            out[item.finding.module] = out.get(item.finding.module, 0) + 1
        return dict(sorted(out.items()))

    @property
    def total(self) -> int:
        return len(self.located)

    def summary(self) -> dict[str, Any]:
        waived = sum(1 for item in self.located if item.waived)
        return {
            "board": self.profile.name,
            "total": self.total,
            "high": self.count("high"),
            "medium": self.count("medium"),
            "low": self.count("low"),
            "waived": waived,
            "clusters": len(self.clusters),
            "clusterHigh": sum(1 for c in self.clusters if c.severity == "high"),
            "modules": self.module_counts(),
            "zones": dict(self.zone_histogram),
            "rulesRun": self.plan.run_count,
            "rulesSkipped": self.plan.skip_count,
            "rejectedOverrides": list(self.rejected_overrides),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": "4",
            "profile": self.profile.to_dict(),
            "plan": self.plan.to_dict(),
            "summary": self.summary(),
            "clusters": [c.to_dict() for c in self.clusters],
            "findings": [item.to_dict() for item in self.located],
            "waivers": {
                "active": [w.to_dict() for w in self.waivers],
                "rejected": list(self.waiverRejected),
                "warnings": list(self.waiverWarnings),
            },
        }


def _engine(config: Optional[RuleConfig], command: str) -> RuleEngine:
    engine = RuleEngine(config=config or RuleConfig(), command=command)
    for desc in all_descriptors():
        engine.register(desc)
    return engine


def build_review(board: Any, config: Optional[RuleConfig] = None,
                 command: str = "",
                 waivers: Optional[Any] = None) -> ReviewResult:
    engine = _engine(config, command)
    profile = build_profile(board, engine.ctx)

    plan = build_plan(profile, engine.descriptors())

    # 只跑调度选中的规则；未选中的规则不进入执行队列。
    engine.select(plan.selected)
    findings = engine.run(board)
    findings.sort(key=lambda f: (-SEVERITY_RANK.get(f.severity, 3),
                                 f.module, f.rule_id))

    located = [LocatedFinding(finding=f, location=locate(board, f.evidences[0])
                              if f.evidences else Location("", "", None, None,
                                                           "", "", ""))
               for f in findings]
    clusters = group((item.finding, item.location.zone) for item in located)
    apply_waivers(located, waivers)

    return ReviewResult(
        profile=profile, plan=plan, located=located, clusters=clusters,
        rejected_overrides=list(engine.config.rejected_overrides),
        zone_histogram=zone_histogram([item.location for item in located]),
        waivers=list(getattr(waivers, "active", []) or []),
        waiverRejected=list(getattr(waivers, "rejected", []) or []),
        waiverWarnings=list(getattr(waivers, "warnings", []) or []),
    )


def review_manifest(path: str, config_path: Optional[str] = None,
                    command: str = "",
                    waiver_path: str = "") -> ReviewResult:
    from ..parser.manifest import parse_manifest
    config = RuleConfig.load(config_path) if config_path else RuleConfig()
    book = load_waivers(waiver_path, all_descriptors())
    return build_review(parse_manifest(path), config=config, command=command,
                        waivers=book)


__all__ = ["ReviewResult", "LocatedFinding", "build_review", "review_manifest",
           "RuleContext"]
