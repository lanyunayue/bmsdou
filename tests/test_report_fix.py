# -*- coding: utf-8 -*-
"""阶段 4 · 报告与整改计划单测。

重点不是「能渲染」，而是：
  * 报告里每条结论都能对上结构化数据（不出现无证据的结论）；
  * 整改计划里的自动项必须通过干跑验证；干跑不通过的必须降级为人工项。
"""
import json
import os
import tempfile
import unittest

from bmsdou.agent import review_manifest
from bmsdou.fix.plan import build_plan, dry_run
from bmsdou.parser.manifest import parse_manifest
from bmsdou.report.markdown import render_markdown, write_reports

RISK = "boards/bms-risk-board/ground-truth-manifest.json"
FIXED = "boards/bms-fixed-board/ground-truth-manifest.json"


class ReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.risk = review_manifest(RISK)
        cls.fixed = review_manifest(FIXED)
        cls.md = render_markdown(cls.risk, meta={"source": "test"})

    def test_headline_numbers(self):
        self.assertIn("31", self.md)
        self.assertIn("结论概览", self.md)

    def test_every_finding_has_position_and_replay(self):
        for item in self.risk.located:
            self.assertIn(item.location.zone, self.md)
            self.assertTrue(item.finding.evidences)
        self.assertIn("--rule", self.md)

    def test_scheduling_log_appendix(self):
        self.assertIn("调度日志", self.md)
        for step in self.risk.plan.steps:
            self.assertIn(step.rule_id, self.md)

    def test_clean_board_report(self):
        md = render_markdown(self.fixed)
        self.assertIn("未发现规则可判定的风险", md)

    def test_write_both_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_reports(self.risk, tmp)
            self.assertTrue(os.path.exists(paths["markdown"]))
            data = json.loads(open(paths["json"], encoding="utf-8").read())
            self.assertEqual(data["summary"]["total"], 31)
            self.assertEqual(len(data["findings"]), 31)
            self.assertEqual(len(data["plan"]["steps"]), 27)


class FixPlanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = review_manifest(RISK)
        cls.board = parse_manifest(RISK)
        cls.plan = build_plan(cls.result, cls.board)

    def test_every_finding_gets_an_op(self):
        covered = {(o.ref, r) for o in self.plan.ops for r in o.rule_ids}
        for item in self.result.located:
            ref = item.finding.evidences[0].ref
            self.assertIn((ref, item.finding.rule_id), covered)

    def test_auto_ops_are_verified(self):
        for op in self.plan.ops:
            if op.kind == "replace_part":
                self.assertTrue(op.verified, op.ref)
                self.assertTrue(op.to_part)

    def test_known_auto_fixes_present(self):
        pairs = {(o.ref, o.to_part) for o in self.plan.ops if o.kind == "replace_part"}
        self.assertIn(("D1", "SMBJ16A"), pairs)
        # F1 优先选同系列（台湾陆海 nSMD 系列）24V 以上的等流件：换型要过 EDA 符号几何校验
        self.assertIn(("F1", "nSMD075-33V"), pairs)

    def test_pptc_keeps_hold_current(self):
        """PPTC 换型不得降低保持电流：保护点不能被顺手改掉。"""
        from bmsdou.rules.library import default_library
        lib = default_library()
        for op in self.plan.ops:
            if op.kind != "replace_part":
                continue
            old, new = lib.spec(op.from_part), lib.spec(op.to_part)
            if old.get("hold_current") and new.get("hold_current"):
                self.assertGreaterEqual(float(new["hold_current"]),
                                        float(old["hold_current"]), op.ref)

    def test_dry_run_rejects_bad_swap(self):
        """把一个 1k 电阻换成 10k：会改变分压比，干跑必须拒绝或至少不通过。"""
        ok, note = dry_run(self.board, "R1", "0603WAF1002T5E",
                           ["bom.resistor_power"])
        self.assertFalse(ok, note)

    def test_dry_run_accepts_tvs_swap(self):
        ok, note = dry_run(self.board, "D1", "SMBJ16A", ["bom.tvs_clamp"])
        self.assertTrue(ok, note)

    def test_plan_markdown_mentions_both_kinds(self):
        md = self.plan.to_markdown()
        if self.plan.auto_count:
            self.assertIn("可自动回写", md)
        if self.plan.manual_count:
            self.assertIn("需人工整改", md)

    def test_plan_jsonable(self):
        data = self.plan.to_dict()
        self.assertEqual(data["autoOps"], self.plan.auto_count)
        self.assertEqual(len(data["ops"]), len(self.plan.ops))


if __name__ == "__main__":
    unittest.main()
