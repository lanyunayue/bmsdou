# -*- coding: utf-8 -*-
"""交付卫生：报告与日志里不许出现构建机的绝对路径、盘符、用户目录。"""
import os
import re
import unittest

from bmsdou.agent.review import review_manifest
from bmsdou.report.markdown import render_markdown
from bmsdou.report.provenance import build_provenance, public_path, ruleset_digest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RISK = os.path.join(ROOT, "boards", "bms-risk-board", "ground-truth-manifest.json")
FIXED = os.path.join(ROOT, "boards", "bms-fixed-board", "ground-truth-manifest.json")

LEAK = re.compile(r"[A-Za-z]:\\|/Users/|/home/|AppData|Users\\")


class ProvenanceTest(unittest.TestCase):
    def test_ruleset_digest_is_sha256(self):
        digest = ruleset_digest()
        self.assertEqual(len(digest), 64)
        self.assertTrue(all(c in "0123456789abcdef" for c in digest))

    def test_ruleset_digest_is_stable(self):
        self.assertEqual(ruleset_digest(), ruleset_digest())

    def test_public_path_strips_drive(self):
        out = public_path(r"D:\bmsdou\repo\boards\a.eprj3", cwd="E:\\x")
        self.assertNotIn(":", out)
        self.assertTrue(out.endswith("a.eprj3"))

    def test_public_path_relative_kept(self):
        self.assertEqual(public_path("boards/x/m.json", cwd=ROOT), "boards/x/m.json")

    def test_input_digest_matches_file(self):
        prov = build_provenance(RISK, cwd=ROOT)
        self.assertEqual(len(prov["inputSha256"]), 64)
        self.assertEqual(prov["inputPath"], "boards/bms-risk-board/ground-truth-manifest.json")
        self.assertNotIn(":", prov["inputPath"])


class ReportHygieneTest(unittest.TestCase):
    def test_report_markdown_has_no_local_paths(self):
        for path in (RISK, FIXED):
            result = review_manifest(path, command="python -m bmsdou review %s" % path)
            prov = build_provenance(path, cwd=ROOT)
            text = render_markdown(result, meta={
                "version": "bmsdou test", "generated_at": "2026-01-01 00:00",
                "provenance": prov})
            self.assertIsNone(LEAK.search(text),
                              "报告里出现了本机路径：%s" % LEAK.search(text))


if __name__ == "__main__":
    unittest.main()
