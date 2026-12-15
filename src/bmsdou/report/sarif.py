# -*- coding: utf-8 -*-
"""阶段 5 · SARIF 2.1.0 输出器（让结论进通用工具链）。

SARIF（Static Analysis Results Interchange Format）2.1.0 是 OASIS 标准，
GitHub Code Scanning、VS Code、SonarQube 等工具都能直接消费。本模块把
`ReviewResult` 里已由规则引擎判定的结构化结论映射成合规 SARIF，不改判据、
不新增结论——每条 result 都能回放到规则引擎的证据链（证据契约口径）。

映射口径（预注册，测试锁定）：
  * tool.driver.rules  = 本次参与判定的规则（reportingDescriptor）
  * result.ruleId      = Finding.rule_id
  * result.level       = high→error / medium→warning / low→note
  * result.locations   = 证据器件引脚的原理图坐标（physicalLocation.region）
  * result.properties  = 模块 / 置信度 / 风险簇 / 复现命令
  * run.properties     = 规则集指纹 / 输入指纹 / 板级画像 / 汇总指标

注意：Bmsdou 的坐标是原理图 mm 坐标，不是源码行列号。SARIF 的
`physicalLocation.region` 允许只给 startLine/startColumn，此处用 `properties`
承载原始坐标与网络名，并在 `artifactLocation.uri` 标注逻辑图页，避免把
原理图坐标伪装成源码行号（反幻觉：不臆造语义）。
"""
from __future__ import annotations

import json
from typing import Any, Optional

from ..agent.review import ReviewResult
from .provenance import scrub_obj

SARIF_VERSION = "2.1.0"
SARIF_SCHEMA = ("https://json.schemastore.org/sarif-2.1.0.json")
TOOL_NAME = "Bmsdou"
SEVERITY_TO_LEVEL = {"high": "error", "medium": "warning", "low": "note"}


def _rule_descriptors(result: ReviewResult) -> list[dict[str, Any]]:
    """从本次调度日志与结论汇总规则清单（去重、稳定序）。"""
    seen: dict[str, dict[str, Any]] = {}
    # 结论涉及的规则优先（带标题与等级）。
    for item in result.located:
        f = item.finding
        rid = f.rule_id
        if rid in seen:
            continue
        seen[rid] = {
            "id": rid,
            "name": rid.replace(".", "_"),
            "shortDescription": {"text": f.title},
            "fullDescription": {"text": f.message},
            "defaultConfiguration": {
                "level": SEVERITY_TO_LEVEL.get(f.severity, "warning")},
            "properties": {
                "module": f.module,
                "type": f.type,
                "safetyCritical": f.module == "hv_isolation",
            },
        }
    # 参与调度但未命中的规则也登记（含按适用性跳过的），便于工具链展示完整规则集。
    for step in getattr(result.plan, "steps", []) or []:
        rid = getattr(step, "rule_id", "")
        if rid and rid not in seen:
            seen[rid] = {
                "id": rid,
                "name": rid.replace(".", "_"),
                "defaultConfiguration": {
                    "level": SEVERITY_TO_LEVEL.get(
                        getattr(step, "severity", ""), "warning")},
                "properties": {
                    "module": getattr(step, "module", ""),
                    "decision": getattr(step, "decision", ""),
                    "skipReason": getattr(step, "reason", ""),
                },
            }
    return [seen[k] for k in sorted(seen)]


def _locations(item: Any) -> list[dict[str, Any]]:
    """把证据对象映射成 SARIF locations；坐标进 properties，不伪造成源码行。"""
    f = item.finding
    loc = item.location
    ev = f.evidences[0] if f.evidences else None
    props: dict[str, Any] = {
        "zone": getattr(loc, "zone", ""),
        "zoneLabel": getattr(loc, "zoneLabel", ""),
    }
    if ev is not None:
        if ev.ref:
            props["ref"] = ev.ref
        if ev.pin:
            props["pin"] = ev.pin
        if ev.net:
            props["net"] = ev.net
        if ev.x is not None and ev.y is not None:
            props["schematicXY"] = [ev.x, ev.y]
        if ev.value:
            props["value"] = ev.value
        if ev.command:
            props["reproduce"] = ev.command
    physical: dict[str, Any] = {
        "artifactLocation": {"uri": "schematic://%s" % (getattr(loc, "page", "") or "board")},
    }
    return [{"physicalLocation": physical, "properties": props}]


def _cluster_index(result: ReviewResult) -> dict[str, str]:
    out: dict[str, str] = {}
    for c in result.clusters:
        for finding in getattr(c, "findings", []) or []:
            out[finding.rule_id] = c.cluster_id
    return out


def build_sarif(result: ReviewResult, meta: Optional[dict[str, Any]] = None,
                version: str = TOOL_NAME) -> dict[str, Any]:
    """把审查结果转换成 SARIF 2.1.0 文档（纯函数，不写盘）。"""
    meta = meta or {}
    prov = meta.get("provenance") or {}
    s = result.summary()
    clusters = _cluster_index(result)
    results: list[dict[str, Any]] = []
    for item in result.located:
        f = item.finding
        entry: dict[str, Any] = {
            "ruleId": f.rule_id,
            "level": SEVERITY_TO_LEVEL.get(f.severity, "warning"),
            "message": {"text": "%s：%s" % (f.title, f.message)},
            "locations": _locations(item),
            "properties": {
                "module": f.module,
                "confidence": f.confidence,
                "degraded": bool(f.degraded),
                "waived": bool(item.waived),
            },
        }
        if f.rule_id in clusters:
            entry["properties"]["clusterId"] = clusters[f.rule_id]
        if f.evidences and f.evidences[0].command:
            entry["properties"]["reproduce"] = f.evidences[0].command
        results.append(entry)

    run_props: dict[str, Any] = {
        "board": s["board"],
        "componentCount": result.profile.component_count,
        "netCount": result.profile.net_count,
        "summary": {
            "total": s["total"], "high": s["high"], "medium": s["medium"],
            "low": s["low"], "clusters": s["clusters"],
            "rulesRun": s["rulesRun"], "rulesSkipped": s["rulesSkipped"],
        },
    }
    if prov.get("rulesetSha256"):
        run_props["rulesetSha256"] = prov["rulesetSha256"]
    if prov.get("inputSha256"):
        run_props["inputSha256"] = prov["inputSha256"]
    if meta.get("command"):
        run_props["reproduceCommand"] = meta["command"]

    doc: dict[str, Any] = {
        "version": SARIF_VERSION,
        "$schema": SARIF_SCHEMA,
        "runs": [{
            "tool": {"driver": {
                "name": TOOL_NAME,
                "version": version,
                "informationUri": "https://github.com/lanyunayue/bmsdou",
                "rules": _rule_descriptors(result),
            }},
            "results": results,
            "properties": run_props,
        }],
    }
    # 路径脱敏：SARIF 里不该出现本机绝对路径。
    return scrub_obj(doc)


def write_sarif(result: ReviewResult, path: str,
                meta: Optional[dict[str, Any]] = None,
                version: str = TOOL_NAME) -> str:
    """生成并写出 SARIF 文件，返回路径。"""
    doc = build_sarif(result, meta=meta, version=version)
    import os
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return path
