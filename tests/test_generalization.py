# -*- coding: utf-8 -*-
"""泛化验证脚本单测：结构化证据 + 来源诚实标注 + 异常降级。

不依赖 EDA，用仓库内 555 manifest 验证全链路；断言脚本如实标注 thirdParty，
且把"结论数为 0"如实记录（不硬凑风险），异常输入记成证据而非裸抛。
"""
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_SRC = os.path.join(_ROOT, "src")
_TOOls = os.path.join(_ROOT, "tools")
for p in (_SRC, _TOOls):
    if p not in sys.path:
        sys.path.insert(0, p)

from generalization_check import SAMPLES, verify  # noqa: E402

MANIFEST = "boards/555-practice/555-practice.manifest.json"


class GeneralizationTest(unittest.TestCase):
    def test_manifest_full_chain(self):
        rec = verify(MANIFEST, "测试来源")
        self.assertTrue(rec["exists"])
        self.assertTrue(rec["parsed"])
        self.assertEqual(rec["componentCount"], 10)
        self.assertEqual(rec["netCount"], 7)
        self.assertTrue(rec["tracebackFree"])
        f = rec["facts"]
        self.assertTrue(f["opened"] and f["structuredParse"] and f["skipExplained"])

    def test_zero_findings_reported_honestly(self):
        # 555 板无 BMS 风险：结论数如实为 0，不应硬凑。
        rec = verify(MANIFEST, "测试来源")
        self.assertEqual(rec["total"], 0)
        self.assertTrue(rec["facts"]["noForcedFindings"])

    def test_third_party_flag_is_honest(self):
        # 555 练习板不是开源广场工程，必须标 False，脚本不冒充第三方。
        rec = verify(MANIFEST, "官方教程练习板", third_party=False)
        self.assertFalse(rec["thirdParty"])
        for s in SAMPLES:
            if "555" in s["name"]:
                self.assertFalse(s.get("third_party", False))

    def test_missing_file_is_evidence_not_crash(self):
        rec = verify("no/such/board.eprj3", "测试", online=False)
        self.assertFalse(rec["exists"])
        self.assertIn("error", rec)
        self.assertNotIn("parsed", rec)  # 明确未解析，不是崩溃

    def test_fingerprints_recorded(self):
        rec = verify(MANIFEST, "测试来源")
        self.assertEqual(len(rec["inputSha256"]), 64)
        self.assertEqual(len(rec["rulesetSha256"]), 64)


if __name__ == "__main__":
    unittest.main()
