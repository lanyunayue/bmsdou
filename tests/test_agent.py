# -*- coding: utf-8 -*-
"""阶段 4 · Agent 层单测：画像、调度日志、定位、聚类、编排。

断言都用两块真实演示板，不造玩具样例。
"""
import unittest

from bmsdou.agent import build_profile, build_plan, build_review, review_manifest
from bmsdou.agent.locator import zone_of, zone_histogram
from bmsdou.parser.manifest import parse_manifest
from bmsdou.rules import build_engine

RISK = "boards/bms-risk-board/ground-truth-manifest.json"
FIXED = "boards/bms-fixed-board/ground-truth-manifest.json"


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.engine = build_engine()
        self.risk = parse_manifest(RISK)
        self.fixed = parse_manifest(FIXED)

    def test_risk_profile_facts(self):
        p = build_profile(self.risk, self.engine.ctx)
        self.assertEqual(p.component_count, 27)
        self.assertEqual(p.net_count, 19)
        for tag in ("hv", "relay", "shunt", "opto", "opamp", "mcu", "driver",
                    "crystal", "can", "tvs", "pptc", "connector"):
            self.assertTrue(p.has(tag), "缺标签 %s" % tag)
        self.assertAlmostEqual(p.rails["BAT+"], 14.6, places=2)

    def test_fixed_profile_has_split_ground(self):
        p = build_profile(self.fixed, self.engine.ctx)
        self.assertTrue(p.has("split_ground"))
        self.assertIn("SHUNT_GND", p.isolated_grounds)

    def test_profile_is_jsonable(self):
        p = build_profile(self.risk, self.engine.ctx).to_dict()
        self.assertEqual(p["classes"].get("relay"), 1)
        self.assertIn("hv", p["tags"])


class PlannerTest(unittest.TestCase):
    def test_plan_covers_every_rule(self):
        engine = build_engine()
        profile = build_profile(parse_manifest(RISK), engine.ctx)
        plan = build_plan(profile, engine.descriptors())
        self.assertEqual(len(plan.steps), len(engine.descriptors()))
        for step in plan.steps:
            self.assertIn(step.decision, ("run", "skip"))
            self.assertTrue(step.reason)

    def test_skip_needs_reason_and_never_runs(self):
        engine = build_engine()
        board = parse_manifest(FIXED)
        profile = build_profile(board, engine.ctx)
        plan = build_plan(profile, engine.descriptors())
        skipped = [s for s in plan.steps if s.decision == "skip"]
        for step in skipped:
            self.assertIn("不存在", step.reason)
            self.assertNotIn(step.rule_id,
                             [d.spec.rule_id for d in plan.selected])

    def test_minimal_board_skips_most_rules(self):
        """只有电阻和两个网络的极简板：大部分规则应被判为不适用。"""
        from bmsdou.rules.fixture import build_board
        board = build_board({
            "components": [{"ref": "R1", "pins": {"1": {}, "2": {}}}],
            "nets": [{"name": "BAT+", "pins": [["R1", "1"]]},
                     {"name": "GND", "pins": [["R1", "2"]]}],
        })
        engine = build_engine()
        plan = build_plan(build_profile(board, engine.ctx), engine.descriptors())
        self.assertGreater(plan.skip_count, plan.run_count)
        self.assertTrue(all(s.reason for s in plan.steps if s.decision == "skip"))


class LocatorTest(unittest.TestCase):
    def test_zone_grid(self):
        self.assertEqual(zone_of(0, 0, 100, 100)[0], "A1")
        self.assertEqual(zone_of(99, 99, 100, 100)[0], "C3")
        self.assertEqual(zone_of(50, 50, 100, 100)[0], "B2")
        self.assertEqual(zone_of(-5, 999, 100, 100)[0], "A3")

    def test_located_findings_have_zone(self):
        result = review_manifest(RISK)
        for item in result.located:
            self.assertTrue(item.location.zone)
            self.assertTrue(item.location.zoneLabel)
        self.assertTrue(zone_histogram([i.location for i in result.located]))


class ReviewTest(unittest.TestCase):
    def test_risk_summary_and_clusters(self):
        result = review_manifest(RISK)
        s = result.summary()
        self.assertEqual(s["total"], 31)
        self.assertEqual(s["high"] + s["medium"] + s["low"], s["total"])
        self.assertLessEqual(s["clusters"], s["total"])
        self.assertEqual(s["clusters"], len(result.clusters))
        for c in result.clusters:
            self.assertTrue(c.cluster_id.startswith("R"))
            self.assertTrue(c.refs)

    def test_fixed_board_is_clean(self):
        result = review_manifest(FIXED)
        self.assertEqual(result.total, 0)
        self.assertEqual(result.clusters, [])

    def test_clusters_sorted_by_severity(self):
        result = review_manifest(RISK)
        rank = {"high": 3, "medium": 2, "low": 1}
        ranks = [rank[c.severity] for c in result.clusters]
        self.assertEqual(ranks, sorted(ranks, reverse=True))

    def test_plan_and_summary_consistent(self):
        result = review_manifest(RISK)
        s = result.summary()
        self.assertEqual(s["rulesRun"], len(result.plan.selected))
        self.assertEqual(s["rulesRun"] + s["rulesSkipped"], len(result.plan.steps))

    def test_rule_replay_filter(self):
        result = review_manifest(RISK)
        target = "isolation.shunt_common_ground"
        items = [i for i in result.located if i.finding.rule_id == target]
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0].finding.evidences[0].command)
        self.assertIn("--rule", items[0].finding.evidences[0].command)


if __name__ == "__main__":
    unittest.main()
