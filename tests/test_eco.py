# -*- coding: utf-8 -*-
"""阶段 6 · 纯文件级 ECO 单测。

不依赖 EDA：全用仓库内 bms-risk-board 的真实 .esch2 记录流验证
（定位器件 → 提案 → 原位改写 → 副本隔离 → 幂等）。
官方 `format validate` 复验在单测里不强跑（无 exe 时降级记 skipped）。
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_SRC = os.path.join(_ROOT, "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from bmsdou import eco  # noqa: E402
from bmsdou.agent.review import build_review  # noqa: E402
from bmsdou.errors import BmsdouError  # noqa: E402
from bmsdou.fix.plan import build_plan  # noqa: E402
from bmsdou.parser.manifest import parse_manifest  # noqa: E402
from bmsdou.rules.config import RuleConfig  # noqa: E402

PROJECT = os.path.join(_ROOT, "boards", "bms-risk-board")
MANIFEST = os.path.join(PROJECT, "ground-truth-manifest.json")
ESCH = os.path.join(PROJECT, "sch", "MAIN", "P1.esch2")
CONFIG = os.path.join(_ROOT, "src", "bmsdou", "rules", "config.yaml")


def _text():
    with open(ESCH, "r", encoding="utf-8", newline="") as f:
        return f.read()


def _plan():
    board = parse_manifest(MANIFEST)
    cfg = RuleConfig.load(CONFIG)
    result = build_review(board, config=cfg, command="test")
    return board, build_plan(result, board, config=cfg)


class RecordStreamTest(unittest.TestCase):
    def test_scan_records_offsets_are_valid_json(self):
        text = _text()
        recs = eco.scan_records(text)
        self.assertGreater(len(recs), 15000)
        for r in recs[:50]:
            self.assertEqual(json.loads(text[r.start:r.end]), r.obj)

    def test_locate_component_attributes(self):
        attrs, ref_to_cid = eco.read_project_index(PROJECT)
        self.assertIn("D1", ref_to_cid)
        d1 = attrs[ref_to_cid["D1"]]
        self.assertEqual(eco.attr_value(d1, "Manufacturer Part"), "SMBJ54A")
        self.assertIn("Designator", d1)


class ProposeTest(unittest.TestCase):
    def test_three_auto_ops_become_three_edits(self):
        board, plan = _plan()
        attrs, ref_to_cid = eco.read_project_index(PROJECT)
        edits, skipped = eco.propose(plan, board, attrs, ref_to_cid)
        self.assertEqual([e.ref for e in edits], ["D1", "F1", "U5"])
        self.assertEqual(skipped, [])
        d1 = edits[0]
        self.assertEqual((d1.old, d1.new), ("SMBJ54A", "SMBJ16A"))
        self.assertEqual(d1.attr, "Manufacturer Part")
        self.assertIn("bom.tvs_clamp", d1.rule_ids)

    def test_only_auto_replace_ops_are_proposed(self):
        board, plan = _plan()
        attrs, ref_to_cid = eco.read_project_index(PROJECT)
        edits, _ = eco.propose(plan, board, attrs, ref_to_cid)
        auto_ids = {o.op_id for o in plan.ops
                    if o.kind == "replace_part" and o.verified}
        self.assertEqual({e.op_id for e in edits}, auto_ids)
        self.assertEqual(len(edits), plan.auto_count)


class ApplyTest(unittest.TestCase):
    def test_in_place_edit_keeps_record_count_and_rest_of_bytes(self):
        text = _text()
        recs = eco.scan_records(text)
        board, plan = _plan()
        attrs, ref_to_cid = eco.read_project_index(PROJECT)
        edits, _ = eco.propose(plan, board, attrs, ref_to_cid)
        new_text, applied, skipped = eco.apply_edits(text, recs, edits)
        self.assertEqual(len(applied), 3)
        self.assertEqual(skipped, [])
        self.assertEqual(len(eco.scan_records(new_text)), len(recs))
        self.assertEqual(len(text) - len(new_text), 5)
        # 重新解析：D1 的 Manufacturer Part 已变，且记录解析数与原件一致
        idx = eco.index_components(eco.scan_records(new_text))
        self.assertEqual(eco.attr_value(idx[edits[0].component_id], "Manufacturer Part"),
                         "SMBJ16A")
        self.assertEqual(eco.attr_value(idx[edits[1].component_id], "Manufacturer Part"),
                         "nSMD075-33V")
        self.assertEqual(eco.attr_value(idx[edits[2].component_id], "Manufacturer Part"),
                         "SN65HVD230DR")

    def test_apply_eco_isolated_from_source(self):
        board, plan = _plan()
        attrs, ref_to_cid = eco.read_project_index(PROJECT)
        edits, _ = eco.propose(plan, board, attrs, ref_to_cid)
        before = eco._sha256(ESCH)
        tmp = tempfile.mkdtemp(prefix="bmsdou-eco-")
        try:
            out = os.path.join(tmp, "out")
            res = eco.apply_eco(PROJECT, out, edits, exe="", validate=False)
            self.assertEqual(len(res["applied"]), 3)
            self.assertEqual(res["validate"]["ok"], None)
            self.assertEqual(before, eco._sha256(ESCH))
            changed = os.path.join(out, "sch", "MAIN", "P1.esch2")
            self.assertNotEqual(before, eco._sha256(changed))
            self.assertNotEqual(res["beforeSha256"], res["afterSha256"])
            # 输出工程里 D1 的 Manufacturer Part 已变
            a2, r2 = eco.read_project_index(out)
            self.assertEqual(eco.attr_value(a2[r2["D1"]], "Manufacturer Part"), "SMBJ16A")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_second_run_is_idempotent(self):
        board, plan = _plan()
        attrs, ref_to_cid = eco.read_project_index(PROJECT)
        edits, _ = eco.propose(plan, board, attrs, ref_to_cid)
        tmp = tempfile.mkdtemp(prefix="bmsdou-eco-")
        try:
            out = os.path.join(tmp, "out")
            eco.apply_eco(PROJECT, out, edits, exe="", validate=False)
            attrs2, ref2 = eco.read_project_index(out)
            edits2, skipped2 = eco.propose(plan, board, attrs2, ref2)
            self.assertEqual(edits2, [])
            self.assertEqual(len(skipped2), 3)
            self.assertTrue(all("不一致" in s["reason"] or "幂等" in s["reason"]
                                for s in skipped2))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class ReportTest(unittest.TestCase):
    def test_markdown_states_before_after_and_pending(self):
        board, plan = _plan()
        attrs, ref_to_cid = eco.read_project_index(PROJECT)
        edits, _ = eco.propose(plan, board, attrs, ref_to_cid)
        tmp = tempfile.mkdtemp(prefix="bmsdou-eco-")
        try:
            out = os.path.join(tmp, "out")
            res = eco.apply_eco(PROJECT, out, edits, exe="", validate=False)
            report = {
                "board": "bms-risk-board", "project": res["project"],
                "outProject": res["outProject"], "generatedAt": "2026-12-15 16:30",
                "applied": [e.to_dict() for e in res["applied"]],
                "skipped": [], "validate": res["validate"],
                "summary": {"findingsBefore": 31, "highBefore": 15,
                            "findingsAfter": None, "highAfter": None},
            }
            md = eco.render_markdown(report)
            self.assertIn("| 审查结论条数 | 31 | — |", md)
            self.assertIn("SMBJ16A", md)
            self.assertIn("需人工同步", md)
            jp = os.path.join(out, "eco-record.json")
            eco.write_report(report, jp, "")
            self.assertTrue(json.load(open(jp, encoding="utf-8"))["applied"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class ErrorPathTest(unittest.TestCase):
    def test_missing_project_raises_bmsdou_error(self):
        with self.assertRaises(BmsdouError):
            eco.resolve_project("no/such/project")

    def test_out_cannot_equal_source(self):
        with self.assertRaises(BmsdouError):
            eco.apply_eco(PROJECT, PROJECT, [], exe="", validate=False)

    def test_edit_on_stale_value_is_skipped_not_crashed(self):
        text = _text()
        recs = eco.scan_records(text)
        board, plan = _plan()
        attrs, ref_to_cid = eco.read_project_index(PROJECT)
        edits, _ = eco.propose(plan, board, attrs, ref_to_cid)
        stale = eco.Edit(op_id="X", ref="D1", component_id=edits[0].component_id,
                         attr="Manufacturer Part", old="NOT_THE_VALUE", new="ZZZ")
        _new, applied, skipped = eco.apply_edits(text, recs, [stale])
        self.assertEqual(applied, [])
        self.assertEqual(len(skipped), 1)


if __name__ == "__main__":
    unittest.main()
