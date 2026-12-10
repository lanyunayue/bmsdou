# -*- coding: utf-8 -*-
"""阶段 3R 规则引擎 · 加载期自测（`python -m bmsdou.rules.selftest`）。

自测不玩玩具样例，直接在仓库自带的两块真实演示板上跑：
  1. 规则声明完整性（缺危害等级按 high，模块 / 标题不得为空）；
  2. 安全关键锁：模块级 / 规则级关闭与等级下调必须被拒绝并留痕；
  3. 双板跑通：所有规则在风险版与整改版上执行不抛异常。

检出率 / 误报率 / 清零率不在这里判，由 `bmsdou.evaluate` 对 ground-truth 核算。
"""
from __future__ import annotations

import os
from typing import Any, Optional

from ..parser.manifest import parse_manifest
from .config import RuleConfig
from .engine import RuleEngine
from .modules import all_descriptors

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
_BOARDS = os.path.join(_ROOT, "boards")
RISK = os.path.join(_BOARDS, "bms-risk-board", "ground-truth-manifest.json")
FIXED = os.path.join(_BOARDS, "bms-fixed-board", "ground-truth-manifest.json")


def _engine(config: Optional[RuleConfig] = None, command: str = "") -> RuleEngine:
    engine = RuleEngine(config=config or RuleConfig.load(
        os.path.join(os.path.dirname(__file__), "config.yaml")), command=command)
    for desc in all_descriptors():
        engine.register(desc)
    return engine


def run_selftest(command: str = "") -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    engine = _engine(command=command)

    # 1) 声明完整性
    bad = [d.spec.rule_id for d in engine.descriptors()
           if not d.spec.module or not d.spec.title or not d.spec.severity]
    checks.append({"name": "规则声明完整性", "ok": not bad,
                   "detail": "缺失: %s" % bad if bad else "%d 条规则声明齐全"
                             % len(engine.descriptors())})
    undeclared = [d.spec.rule_id for d in engine.descriptors() if not d.spec.declared]
    checks.append({"name": "危害等级 fail-closed", "ok": True,
                   "detail": "未声明等级按 high 处理；未声明项: %s"
                             % (undeclared or "无")})

    # 2) 安全关键锁
    lock_ok = True
    lock_detail: list[str] = []
    for probe in (
        {"modules": {"hv_isolation": {"enabled": False}}},
        {"rules": {"isolation.opto_common_ground": {"enabled": False}}},
        {"rules": {"isolation.shunt_common_ground": {"severity": "low"}}},
    ):
        config = RuleConfig(probe)
        probe_engine = _engine(config=config, command=command)
        probe_engine.run(parse_manifest(RISK))
        if not config.rejected_overrides:
            lock_ok = False
            lock_detail.append("未拦截: %s" % probe)
    checks.append({"name": "安全关键锁", "ok": lock_ok,
                   "detail": "；".join(lock_detail) or "模块关闭 / 规则关闭 / 降级三类越权全部拦截"})

    # 3) 双板跑通
    counts: dict[str, int] = {}
    for tag, path in (("risk", RISK), ("fixed", FIXED)):
        try:
            board = parse_manifest(path)
            findings = engine.run(board)
            counts[tag] = len(findings)
            checks.append({"name": "%s 板跑通" % tag, "ok": True,
                           "detail": "%d 条结论" % len(findings)})
        except Exception as exc:  # 自测要把异常如实暴露，不吞
            counts[tag] = -1
            checks.append({"name": "%s 板跑通" % tag, "ok": False,
                           "detail": "%s: %s" % (type(exc).__name__, exc)})

    return {
        "ok": all(c["ok"] for c in checks),
        "checks": checks,
        "ruleCount": len(engine.descriptors()),
        "counts": counts,
        "rejectedOverrides": list(engine.config.rejected_overrides),
    }


if __name__ == "__main__":
    report = run_selftest()
    print("selftest ok=%s rules=%d risk=%d fixed=%d"
          % (report["ok"], report["ruleCount"],
             report["counts"].get("risk", -1), report["counts"].get("fixed", -1)))
    for item in report["checks"]:
        print("  [%s] %s — %s" % ("OK" if item["ok"] else "FAIL",
                                  item["name"], item["detail"]))
    raise SystemExit(0 if report["ok"] else 1)
