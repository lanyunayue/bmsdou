# -*- coding: utf-8 -*-
"""阶段 3 规则引擎单测：selftest 方向、优先级链拦截、结论证据结构、重复注册。"""
import unittest

from bmsdou.rules import (
    RuleConfig, RuleDescriptor, RuleEngine, RuleSpec, analyze_board,
    build_engine, run_selftest,
)
from bmsdou.rules.fixture import build_board
from bmsdou.rules.priority import resolve


def _noop(board, ctx):
    return []


def _desc(rule_id="t.rule", module="topology", severity="high",
          critical=False, fn=_noop):
    return RuleDescriptor(
        spec=RuleSpec(rule_id, module, "测试规则", severity,
                      safety_critical=critical),
        fn=fn,
    )


class SelftestTest(unittest.TestCase):
    def test_selftest_all_green(self):
        result = run_selftest()
        self.assertTrue(result["ok"], result["results"])
        self.assertEqual(result["failed"], 0)
        self.assertGreaterEqual(result["ruleCount"], 11)


class PriorityChainTest(unittest.TestCase):
    def test_safety_critical_close_blocked(self):
        desc = _desc(critical=True)
        config = RuleConfig({"rules": {desc.spec.rule_id: {"enabled": False}}})
        resolution = resolve(desc, config)
        self.assertTrue(resolution.blocked)
        self.assertTrue(resolution.enabled)  # 关闭被拒，仍执行
        self.assertTrue(config.rejected_overrides)

    def test_safety_critical_downgrade_blocked(self):
        desc = _desc(severity="high", critical=True)
        config = RuleConfig({"rules": {desc.spec.rule_id: {"severity": "low"}}})
        resolution = resolve(desc, config)
        self.assertTrue(resolution.blocked)
        self.assertEqual(resolution.severity, "high")
        self.assertTrue(config.rejected_overrides)

    def test_non_critical_override_allowed(self):
        desc = _desc(module="topology", critical=False)
        config = RuleConfig({"rules": {desc.spec.rule_id: {"enabled": False}}})
        resolution = resolve(desc, config)
        self.assertFalse(resolution.blocked)
        self.assertFalse(resolution.enabled)

    def test_module_switch(self):
        engine = build_engine()
        self.assertTrue(engine.config.module_enabled("hv_isolation"))
        engine.config.modules["hv_isolation"]["enabled"] = False
        self.assertFalse(engine.config.module_enabled("hv_isolation"))


class FindingStructureTest(unittest.TestCase):
    def test_analyze_board_evidence_fields(self):
        fixture = {
            "components": [{"ref": "U1", "pins": {"1": {}}}],
            "nets": [{"name": "N1", "pins": [["U1", "1"]]}],
        }
        board = build_board(fixture)
        result = analyze_board(board, command="bmsdou check demo.eprj3")
        self.assertIn("findings", result)
        self.assertIn("rejected_overrides", result)
        for finding in result["findings"]:
            self.assertIn("ruleId", finding)
            self.assertIn("severity", finding)
            for ev in finding["evidences"]:
                self.assertIsInstance(ev, dict)

    def test_dangling_pin_finding_carries_pin(self):
        from bmsdou.rules.evidence import Evidence
        from bmsdou.rules.finding import Finding
        board = build_board({"components": [{"ref": "U1", "pins": {"1": {}}}],
                             "nets": []})
        finding = Finding(
            rule_id="topology.dangling_pin", module="topology",
            type="引脚悬空", title="t", message="m", severity="high",
            evidences=[Evidence.from_pin(board, "U1", "1", command="x")],
        )
        ev = finding.evidences[0]
        self.assertEqual(ev.ref, "U1")
        self.assertEqual(ev.pin, "1")
        self.assertEqual(finding.to_dict()["evidences"][0]["ref"], "U1")

    def test_duplicate_register_rejected(self):
        engine = RuleEngine()
        engine.register(_desc())
        with self.assertRaises(ValueError):
            engine.register(_desc())

    def test_default_severity_fail_closed(self):
        desc = _desc(severity=None)
        self.assertEqual(desc.spec.severity, "high")


if __name__ == "__main__":
    unittest.main()
