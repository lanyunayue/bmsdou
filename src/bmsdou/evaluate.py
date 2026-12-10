# -*- coding: utf-8 -*-
"""阶段 3R 评测脚本：对双板 ground-truth 核算真实指标。

指标口径（预注册，不得事后修改）：
  检出率 = 命中的 GT 条数 / GT 总条数          —— 目标 ≥ 95%
  误报率 = 未命中任何 GT 的结论数 / 结论总数    —— 目标 ≤ 10%
  清零率 = 整改版结论为 0 时记 100%            —— 目标 100%

命中判定：结论所属模块映射到 GT 模块名，且结论证据中的 (位号, 引脚) 与 GT 的
pins 有交集。判定只看工程事实，不看文案。

用法：python -m bmsdou.evaluate [--json out.json]
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Optional

from .parser.manifest import parse_manifest
from .rules.config import RuleConfig
from .rules.engine import RuleEngine
from .rules.evidence import Evidence
from .rules.finding import Finding
from .rules.modules import all_descriptors

# 规则模块键 → 埋点模块名（join 依据，缺一不可）
MODULE_NAMES = {
    "bom_margin": "BOM裕量",
    "topology": "拓扑网表",
    "hv_isolation": "高压隔离",
    "layout_si": "布局SI",
    "low_power": "低功耗通路",
}

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
RISK = os.path.join(_ROOT, "boards", "bms-risk-board", "ground-truth-manifest.json")
FIXED = os.path.join(_ROOT, "boards", "bms-fixed-board", "ground-truth-manifest.json")


def _engine(command: str = "") -> RuleEngine:
    engine = RuleEngine(config=RuleConfig.load(
        os.path.join(os.path.dirname(__file__), "rules", "config.yaml")),
        command=command)
    for desc in all_descriptors():
        engine.register(desc)
    return engine


def _gt_pins(risk: dict[str, Any]) -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for pair in risk.get("pins") or []:
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            out.add((str(pair[0]), str(pair[1])))
    return out


def _finding_pins(finding: Finding) -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for ev in finding.evidences:
        if isinstance(ev, Evidence):
            out.add((ev.ref, str(ev.pin)))
    return out


def _load_gt(path: str) -> list[dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f).get("risks") or []


def evaluate(risk_path: str = RISK, fixed_path: str = FIXED,
             verbose: bool = True) -> dict[str, Any]:
    engine = _engine()
    risk_board = parse_manifest(risk_path)
    fixed_board = parse_manifest(fixed_path)
    gt = _load_gt(risk_path)

    risk_findings = engine.run(risk_board)
    fixed_findings = engine.run(fixed_board)

    hit: dict[str, list[int]] = {}
    matched: set[int] = set()
    for f_idx, finding in enumerate(risk_findings):
        f_module = MODULE_NAMES.get(finding.module)
        f_pins = _finding_pins(finding)
        for item in gt:
            if item.get("module") != f_module:
                continue
            if not (_gt_pins(item) & f_pins):
                continue
            hit.setdefault(item.get("id", "?"), []).append(f_idx)
            matched.add(f_idx)

    missed = [g.get("id") for g in gt if g.get("id") not in hit]
    false_positives = [i for i in range(len(risk_findings)) if i not in matched]

    total_gt = len(gt)
    detection = len(hit) / total_gt if total_gt else 1.0
    fp_rate = len(false_positives) / len(risk_findings) if risk_findings else 0.0
    clear = 1.0 if not fixed_findings else 0.0

    report = {
        "totalGt": total_gt,
        "riskFindings": len(risk_findings),
        "fixedFindings": len(fixed_findings),
        "detected": len(hit),
        "missedIds": missed,
        "detectionRate": round(detection, 4),
        "falsePositiveCount": len(false_positives),
        "falsePositiveRate": round(fp_rate, 4),
        "clearRate": clear,
        "hitDetail": {k: [risk_findings[i].rule_id for i in v]
                      for k, v in sorted(hit.items())},
        "falsePositiveDetail": [
            {"ruleId": risk_findings[i].rule_id,
             "title": risk_findings[i].title,
             "pins": sorted("%s/%s" % (e.ref, e.pin) for e in risk_findings[i].evidences)}
            for i in false_positives
        ],
        "fixedDetail": [
            {"ruleId": f.rule_id, "title": f.title,
             "pins": sorted("%s/%s" % (e.ref, e.pin) for e in f.evidences)}
            for f in fixed_findings
        ],
        "gate": {
            "detectionRate>=0.95": detection >= 0.95,
            "falsePositiveRate<=0.10": fp_rate <= 0.10,
            "clearRate==1.0": clear == 1.0,
        },
    }
    report["gate"]["all"] = all(report["gate"].values())

    if verbose:
        _print(report)
    return report


def _print(report: dict[str, Any]) -> None:
    print("== Bmsdou 规则引擎评测 ==")
    print("GT 埋点 %d 条 | 风险版结论 %d 条 | 整改版结论 %d 条"
          % (report["totalGt"], report["riskFindings"], report["fixedFindings"]))
    print("检出率 %.1f%% (%d/%d)" % (report["detectionRate"] * 100,
                                    report["detected"], report["totalGt"]))
    print("误报率 %.1f%% (%d/%d)" % (report["falsePositiveRate"] * 100,
                                    report["falsePositiveCount"], report["riskFindings"]))
    print("清零率 %.0f%%" % (report["clearRate"] * 100))
    if report["missedIds"]:
        print("未检出: %s" % ",".join(report["missedIds"]))
    for item in report["falsePositiveDetail"]:
        print("  误报 %-38s %s" % (item["ruleId"], ",".join(item["pins"])))
    for item in report["fixedDetail"]:
        print("  整改版残留 %-34s %s" % (item["ruleId"], ",".join(item["pins"])))
    print("测试门: %s" % ("通过" if report["gate"]["all"] else "未通过"))


if __name__ == "__main__":
    out = sys.argv[sys.argv.index("--json") + 1] if "--json" in sys.argv else ""
    result = evaluate()
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print("已写出 %s" % out)
    raise SystemExit(0 if result["gate"]["all"] else 1)
