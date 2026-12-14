# -*- coding: utf-8 -*-
"""报告快照回归：规则口径、等级、证据行一旦漂移，这里必须红。

出现差异时先判断是"预期变更"还是"口径被悄悄改了"：
  * 预期变更 → python tools/update_snapshots.py，并在 commit 里写清原因
  * 不是预期 → 修代码，别改快照
"""
import os
import unittest

from bmsdou.agent.review import review_manifest
from bmsdou.report.snapshot import diff, load, normalize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP = os.path.join(ROOT, "tests", "snapshots")

BOARDS = {
    "bms-risk-board": "boards/bms-risk-board/ground-truth-manifest.json",
    "bms-fixed-board": "boards/bms-fixed-board/ground-truth-manifest.json",
}


class SnapshotTest(unittest.TestCase):
    def _check(self, name: str):
        snap_path = os.path.join(SNAP, name + ".json")
        self.assertTrue(os.path.exists(snap_path),
                        "缺少快照 %s，先跑 python tools/update_snapshots.py" % snap_path)
        actual = normalize(review_manifest(
            os.path.join(ROOT, BOARDS[name]),
            command="python -m bmsdou review %s" % BOARDS[name]).to_dict())
        expected = load(snap_path)
        diffs = diff(expected, actual)
        if diffs:
            head = "\n".join("  - " + d for d in diffs[:12])
            more = "" if len(diffs) <= 12 else "\n  …… 另有 %d 处" % (len(diffs) - 12)
            self.fail("%s 报告与快照不一致（%d 处）：\n%s%s\n"
                      "确认为预期变更后跑 python tools/update_snapshots.py"
                      % (name, len(diffs), head, more))

    def test_risk_board_snapshot(self):
        self._check("bms-risk-board")

    def test_fixed_board_snapshot(self):
        self._check("bms-fixed-board")

    def test_volatile_fields_dropped(self):
        data = normalize({"a": 1, "provenance": {"x": 1}, "generatedAt": "t",
                          "nested": {"generated_at": "t", "b": 2}})
        self.assertEqual(data, {"a": 1, "nested": {"b": 2}})

    def test_diff_detects_change(self):
        self.assertEqual(diff({"a": [1, 2]}, {"a": [1, 2]}), [])
        self.assertTrue(diff({"a": 1}, {"a": 2}))
        self.assertTrue(diff({"a": [1]}, {"a": [1, 2]}))
        self.assertTrue(diff({"a": 1}, {"b": 1}))


if __name__ == "__main__":
    unittest.main()
