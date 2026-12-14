# -*- coding: utf-8 -*-
"""工程豁免（waiver）纪律测试。

重点不是"豁免能不能用"，而是"哪些豁免必须被拒"：高危、安全关键模块、
只写规则不写位号、不写到期日——一条都不许过。
"""
import os
import tempfile
import unittest

import yaml

from bmsdou.agent.review import review_manifest
from bmsdou.rules.modules import all_descriptors
from bmsdou.rules.waiver import ACTIVE, EXPIRED, load_waivers

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RISK = os.path.join(ROOT, "boards", "bms-risk-board", "ground-truth-manifest.json")

GOOD = {
    "ruleId": "layout.can_termination", "ref": "R5",
    "reason": "已换 120Ω 1% 贴片件，实测 119.6Ω，图纸标注待刷新",
    "owner": "硬件组", "expires": "2027-03-31",
}


def _write(items):
    fd, path = tempfile.mkstemp(suffix=".yaml")
    os.close(fd)
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump({"version": 1, "waivers": items}, f, allow_unicode=True)
    return path


class WaiverLoadTest(unittest.TestCase):
    def setUp(self):
        self.descs = all_descriptors()

    def test_missing_file_is_empty(self):
        book = load_waivers("", self.descs)
        self.assertFalse(book)
        self.assertEqual(book.active, [])

    def test_valid_waiver_loads(self):
        book = load_waivers(_write([dict(GOOD)]), self.descs)
        self.assertEqual(len(book.active), 1)
        self.assertEqual(book.rejected, [])
        self.assertEqual(book.items[0].status, ACTIVE)

    def test_reject_high_severity(self):
        item = dict(GOOD, ruleId="bom.tvs_clamp", ref="D1")
        book = load_waivers(_write([item]), self.descs)
        self.assertEqual(book.active, [])
        self.assertIn("高危", book.rejected[0])

    def test_reject_safety_critical_module(self):
        item = dict(GOOD, ruleId="isolation.relay_contact_domain", ref="K1")
        book = load_waivers(_write([item]), self.descs)
        self.assertEqual(book.active, [])
        self.assertIn("安全关键", book.rejected[0])

    def test_reject_without_ref(self):
        item = dict(GOOD)
        item.pop("ref")
        book = load_waivers(_write([item]), self.descs)
        self.assertEqual(book.active, [])
        self.assertIn("位号", book.rejected[0])

    def test_reject_without_expiry(self):
        item = dict(GOOD)
        item.pop("expires")
        book = load_waivers(_write([item]), self.descs)
        self.assertEqual(book.active, [])
        self.assertIn("到期日", book.rejected[0])

    def test_reject_unknown_rule(self):
        book = load_waivers(_write([dict(GOOD, ruleId="no.such.rule")]), self.descs)
        self.assertEqual(book.active, [])
        self.assertIn("未注册", book.rejected[0])

    def test_expired_is_warning_not_active(self):
        book = load_waivers(_write([dict(GOOD, expires="2020-01-01")]), self.descs)
        self.assertEqual(book.active, [])
        self.assertEqual(book.items[0].status, EXPIRED)
        self.assertIn("已过期", book.warnings[0])

    def test_broken_yaml_is_rejected_not_silent(self):
        fd, path = tempfile.mkstemp(suffix=".yaml")
        os.close(fd)
        with open(path, "w", encoding="utf-8") as f:
            f.write("waivers: [oops\n")
        book = load_waivers(path, self.descs)
        self.assertTrue(book.rejected)


class WaiverReviewTest(unittest.TestCase):
    def test_waiver_keeps_finding_and_stats(self):
        """豁免只加标注：结论还在、等级不变、统计不变。"""
        base = review_manifest(RISK)
        book = load_waivers(_write([dict(GOOD)]), all_descriptors())
        waived = review_manifest(RISK, waiver_path=book.path)

        self.assertEqual(base.total, waived.total)
        self.assertEqual(base.summary()["high"], waived.summary()["high"])
        self.assertEqual(waived.summary()["waived"], 1)

        hit = [i for i in waived.located if i.waived]
        self.assertEqual(len(hit), 1)
        self.assertEqual(hit[0].finding.rule_id, "layout.can_termination")
        self.assertEqual(hit[0].finding.severity, "medium")
        self.assertEqual(hit[0].waiver.owner, "硬件组")

    def test_no_waiver_means_no_marker(self):
        base = review_manifest(RISK)
        self.assertEqual(base.summary()["waived"], 0)
        self.assertFalse(any(i.waived for i in base.located))

    def test_waiver_does_not_raise_severity_or_hide_high(self):
        """豁免是弱规则专用，高危一条都不能被藏起来。"""
        book = load_waivers(_write([dict(GOOD, ruleId="bom.tvs_clamp", ref="D1")]),
                            all_descriptors())
        result = review_manifest(RISK, waiver_path=book.path)
        self.assertEqual(result.summary()["high"], 15)
        self.assertEqual(result.summary()["waived"], 0)


if __name__ == "__main__":
    unittest.main()
