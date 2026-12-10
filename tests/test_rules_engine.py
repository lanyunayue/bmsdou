# -*- coding: utf-8 -*-
"""阶段 3R 规则引擎单测：真实板指标、安全关键锁、证据结构、回归。

测试原则：断言真实演示板上的结果，不依赖手写玩具样例；任何一条断言失败都
说明规则层退回「能跑通」水平，而不是「验收口径」水平。
"""
import unittest

from bmsdou.evaluate import evaluate
from bmsdou.parser.manifest import parse_manifest
from bmsdou.rules import (
    RuleConfig, RuleDescriptor, RuleEngine, RuleSpec, analyze_board,
    build_engine, run_selftest,
)
from bmsdou.rules.evidence import Evidence
from bmsdou.rules.finding import Finding
from bmsdou.rules.fixture import build_board
from bmsdou.rules.modules import bom as bom_rules
from bmsdou.rules.priority import resolve

RISK = "boards/bms-risk-board/ground-truth-manifest.json"
FIXED = "boards/bms-fixed-board/ground-truth-manifest.json"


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
        self.assertTrue(result["ok"], result["checks"])
        self.assertGreaterEqual(result["ruleCount"], 26)
        self.assertGreater(result["counts"]["risk"], 0)


class RealBoardMetricsTest(unittest.TestCase):
    """验收口径：检出率 ≥95%、误报率 ≤10%、整改版清零。"""

    @classmethod
    def setUpClass(cls):
        cls.report = evaluate(verbose=False)

    def test_detection_rate(self):
        self.assertGreaterEqual(self.report["detectionRate"], 0.95,
                                "未检出: %s" % self.report["missedIds"])

    def test_false_positive_rate(self):
        self.assertLessEqual(self.report["falsePositiveRate"], 0.10,
                             self.report["falsePositiveDetail"])

    def test_fixed_board_cleared(self):
        self.assertEqual(self.report["fixedFindings"], 0,
                         self.report["fixedDetail"])

    def test_only_unjudgeable_item_missed(self):
        # B1 需 PCB 就近布局几何，原理图不可判，属已知且有文档记录的局限。
        self.assertEqual(self.report["missedIds"], ["B1"])

    def test_gate_passes(self):
        self.assertTrue(self.report["gate"]["all"])

    def test_every_finding_cites_evidence(self):
        engine = build_engine()
        for path in (RISK, FIXED):
            for finding in engine.run(parse_manifest(path)):
                self.assertTrue(finding.evidences, finding.rule_id)
                for ev in finding.evidences:
                    self.assertTrue(ev.ref and ev.pin, finding.rule_id)
                    self.assertTrue(ev.command, finding.rule_id)


class PriorityChainTest(unittest.TestCase):
    def test_safety_critical_module_close_blocked(self):
        """回归：整模块关闭安规模块必须被拒，不能裸奔。"""
        desc = _desc(module="hv_isolation", critical=True)
        config = RuleConfig({"modules": {"hv_isolation": {"enabled": False}}})
        resolution = resolve(desc, config)
        self.assertTrue(resolution.blocked)
        self.assertTrue(resolution.enabled)
        self.assertTrue(config.rejected_overrides)

    def test_module_close_blocks_engine_run(self):
        engine = build_engine()
        engine.config.modules["hv_isolation"]["enabled"] = False
        findings = engine.run(parse_manifest(RISK))
        self.assertTrue(any(f.module == "hv_isolation" for f in findings))
        self.assertTrue(engine.config.rejected_overrides)
        self.assertFalse([f for f in findings if f.module == "bom_margin"] == [],
                         "其他模块不应被牵连关闭")

    def test_safety_critical_close_blocked(self):
        desc = _desc(critical=True)
        config = RuleConfig({"rules": {desc.spec.rule_id: {"enabled": False}}})
        resolution = resolve(desc, config)
        self.assertTrue(resolution.blocked)
        self.assertTrue(resolution.enabled)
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
        self.assertFalse(config.rejected_overrides)

    def test_non_critical_module_close_allowed(self):
        engine = build_engine()
        engine.config.modules["layout_si"]["enabled"] = False
        findings = engine.run(parse_manifest(RISK))
        self.assertFalse([f for f in findings if f.module == "layout_si"])
        self.assertFalse(engine.config.rejected_overrides)


class RegressionTest(unittest.TestCase):
    def test_vss_pin_is_not_supply(self):
        """回归：VSSA/VSS 是地脚，不能当供电脚判电压范围。"""
        self.assertFalse(bom_rules._is_supply_pin("VSSA"))
        self.assertFalse(bom_rules._is_supply_pin("VSS"))
        self.assertTrue(bom_rules._is_supply_pin("VDD_2"))
        self.assertTrue(bom_rules._is_supply_pin("VCC"))

    def test_tvs_not_counted_as_indicator(self):
        """回归：SMBJ54A 是 TVS，不能被当指示灯依赖。"""
        board = parse_manifest(RISK)
        engine = build_engine()
        findings = engine.run(board)
        led_refs = {ev.ref for f in findings
                    if f.rule_id == "low_power.led_always_on" for ev in f.evidences}
        self.assertNotIn("D1", led_refs)
        self.assertIn("D3", led_refs)

    def test_deterministic_runs(self):
        board = parse_manifest(RISK)
        first = [(f.rule_id, tuple((e.ref, e.pin) for e in f.evidences))
                 for f in build_engine().run(board)]
        second = [(f.rule_id, tuple((e.ref, e.pin) for e in f.evidences))
                  for f in build_engine().run(board)]
        self.assertEqual(first, second)

    def test_runs_on_unrelated_board(self):
        """回归：规则不得只为两块演示板写死，陌生板照样能跑。"""
        fixture = {
            "components": [{"ref": "R1", "pins": {"1": {}, "2": {}}}],
            "nets": [{"name": "BAT+", "pins": [["R1", "1"]]},
                     {"name": "GND", "pins": [["R1", "2"]]}],
        }
        result = analyze_board(build_board(fixture))
        self.assertIn("findings", result)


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
