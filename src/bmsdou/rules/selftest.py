# -*- coding: utf-8 -*-
"""阶段 3 规则引擎 · 加载期自测（--selftest 一键全跑）。

每条规则自带正例（合规，不应告警）与反例（违规，应告警）向量；加载期逐条
跑通，保证规则注册即可用、正反例方向正确。自测失败不阻断导入，但会在结果
中明确标记，供 CLI / 报告层展示。
"""
from __future__ import annotations

from typing import Any, Optional

from .engine import RuleEngine
from .fixture import build_board
from .registry import RuleContext
from .modules import all_descriptors


def _run_one(desc, fixture: dict[str, Any], ctx: RuleContext) -> list[Any]:
    board = build_board(fixture)
    return desc.fn(board, ctx)


def run_selftest(engine: Optional[RuleEngine] = None,
                 command: str = "") -> dict[str, Any]:
    if engine is None:
        engine = RuleEngine(command=command)
        for desc in all_descriptors():
            engine.register(desc)

    results: list[dict[str, Any]] = []
    passed = 0
    failed = 0

    for desc in engine.descriptors():
        ex = desc.examples
        ctx = RuleContext(thresholds=engine.config.thresholds,
                          part_spec=ex and {}, command=command)
        case: dict[str, Any] = {"ruleId": desc.spec.rule_id, "doc": desc.doc}

        # 正例：合规样例不应产出结论。
        pass_ok = True
        pass_msgs: list[str] = []
        for fixture in ex.get("pass", []):
            ctx.part_spec = fixture.get("part_spec", {})
            findings = _run_one(desc, fixture, ctx)
            if findings:
                pass_ok = False
                pass_msgs.append("正例误报 %d 条" % len(findings))
        case["passOk"] = pass_ok
        case["passMessages"] = pass_msgs

        # 反例：违规样例必须产出结论。
        fail_ok = True
        fail_msgs: list[str] = []
        for fixture in ex.get("fail", []):
            ctx.part_spec = fixture.get("part_spec", {})
            findings = _run_one(desc, fixture, ctx)
            if not findings:
                fail_ok = False
                fail_msgs.append("反例漏报")
        case["failOk"] = fail_ok
        case["failMessages"] = fail_msgs

        ok = pass_ok and fail_ok
        case["ok"] = ok
        if ok:
            passed += 1
        else:
            failed += 1
        results.append(case)

    return {
        "ok": failed == 0,
        "passed": passed,
        "failed": failed,
        "ruleCount": len(engine.descriptors()),
        "results": results,
    }


if __name__ == "__main__":  # `python -m bmsdou.rules.selftest`
    import json
    report = run_selftest()
    print("selftest ok=%s passed=%d failed=%d rules=%d"
          % (report["ok"], report["passed"], report["failed"], report["ruleCount"]))
    if not report["ok"]:
        for item in report["results"]:
            if not item["ok"]:
                print("  FAIL", item["ruleId"], item["passMessages"], item["failMessages"])
        raise SystemExit(1)
    print(json.dumps(report["results"], ensure_ascii=False, indent=2))
