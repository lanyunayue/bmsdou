# -*- coding: utf-8 -*-
"""阶段 4 · 风险簇合并。

同一处电路常被多条规则同时命中（例如分压支路既超功率又是常通耗电）。逐条罗列
会让人误以为问题很多，实际是「一处问题、多个后果」。本模块按「模块 + 共享网络
（无网络时退回共享引脚）」聚成风险簇，簇取簇内最高等级，成员保留各自规则与证据。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from ..rules.finding import Finding

SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1}


@dataclass
class Cluster:
    cluster_id: str
    severity: str
    findings: list[Finding] = field(default_factory=list)
    refs: list[str] = field(default_factory=list)
    nets: list[str] = field(default_factory=list)
    zones: list[str] = field(default_factory=list)
    title: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "clusterId": self.cluster_id,
            "severity": self.severity,
            "title": self.title,
            "refs": list(self.refs),
            "nets": list(self.nets),
            "zones": list(self.zones),
            "ruleIds": [f.rule_id for f in self.findings],
        }


def _key(finding: Finding) -> tuple[str, str]:
    nets = [e.net for e in finding.evidences if e.net]
    if nets:
        return finding.module, "net:" + sorted(set(nets))[0]
    refs = sorted({e.ref for e in finding.evidences if e.ref})
    return finding.module, "ref:" + (refs[0] if refs else "")


def group(pairs: Iterable[tuple[Finding, str]]) -> list[Cluster]:
    """pairs: (结论, 分区) 序列；分区可为空串。"""
    buckets: dict[tuple[str, str], list[tuple[Finding, str]]] = {}
    order: list[tuple[str, str]] = []
    for finding, zone in pairs:
        key = _key(finding)
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append((finding, zone))

    clusters: list[Cluster] = []
    for idx, key in enumerate(order, start=1):
        members = buckets[key]
        findings = [f for f, _ in members]
        severity = max((f.severity for f in findings),
                       key=lambda s: SEVERITY_RANK.get(s, 3))
        refs = sorted({e.ref for f in findings for e in f.evidences if e.ref})
        nets = sorted({e.net for f in findings for e in f.evidences if e.net})
        zones: list[str] = []
        for _, zone in members:
            if zone and zone not in zones:
                zones.append(zone)
        title = findings[0].type if len(findings) == 1 else "%s 等 %d 项" % (
            findings[0].type, len(findings))
        clusters.append(Cluster(
            cluster_id="R%02d" % idx, severity=severity, findings=findings,
            refs=refs, nets=nets, zones=sorted(zones), title=title))

    clusters.sort(key=lambda c: (-SEVERITY_RANK.get(c.severity, 3), c.cluster_id))
    return clusters
