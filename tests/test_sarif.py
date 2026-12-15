# -*- coding: utf-8 -*-
"""SARIF 2.1.0 输出器单测：schema 合规 + 字段映射 + 证据回放 + 脱敏。"""
import json
import unittest

from bmsdou.agent.review import build_review
from bmsdou.cli.main import ROOT
from bmsdou.parser.manifest import parse_manifest
from bmsdou.report.sarif import (
    SARIF_SCHEMA, SARIF_VERSION, SEVERITY_TO_LEVEL, build_sarif,
)

RISK = ROOT + "/boards/bms-risk-board/ground-truth-manifest.json"
FIXED = ROOT + "/boards/bms-fixed-board/ground-truth-manifest.json"


class SarifTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.risk = build_review(parse_manifest(RISK))
        cls.fixed = build_review(parse_manifest(FIXED))

    def test_top_level_schema(self):
        doc = build_sarif(self.risk)
        self.assertEqual(doc["version"], SARIF_VERSION)
        self.assertEqual(doc["$schema"], SARIF_SCHEMA)
        self.assertEqual(len(doc["runs"]), 1)
        run = doc["runs"][0]
        self.assertEqual(run["tool"]["driver"]["name"], "Bmsdou")
        self.assertTrue(run["tool"]["driver"]["rules"])
        self.assertTrue(run["results"])

    def test_result_count_matches_findings(self):
        doc = build_sarif(self.risk)
        self.assertEqual(len(doc["runs"][0]["results"]), self.risk.total)
        self.assertEqual(doc["runs"][0]["properties"]["summary"]["total"],
                         self.risk.total)

    def test_severity_level_mapping(self):
        self.assertEqual(SEVERITY_TO_LEVEL,
                         {"high": "error", "medium": "warning", "low": "note"})
        doc = build_sarif(self.risk)
        levels = {r["level"] for r in doc["runs"][0]["results"]}
        self.assertTrue(levels.issubset({"error", "warning", "note"}))
        # 风险版含高危 → 必须出现 error 级
        self.assertIn("error", levels)

    def test_every_result_has_rule_and_message(self):
        doc = build_sarif(self.risk)
        for r in doc["runs"][0]["results"]:
            self.assertIn("ruleId", r)
            self.assertIn("text", r["message"])
            self.assertTrue(r["locations"])

    def test_evidence_coordinates_in_properties(self):
        doc = build_sarif(self.risk)
        with_coord = [r for r in doc["runs"][0]["results"]
                      if "schematicXY" in r["locations"][0]["properties"]]
        self.assertTrue(with_coord, "至少一条结论应带原理图坐标")
        xy = with_coord[0]["locations"][0]["properties"]["schematicXY"]
        self.assertEqual(len(xy), 2)

    def test_reproduce_command_carried(self):
        doc = build_sarif(self.risk)
        with_repro = [r for r in doc["runs"][0]["results"]
                      if "reproduce" in r["properties"]]
        self.assertTrue(with_repro, "证据链必须带复现命令")

    def test_fingerprints_when_provided(self):
        meta = {"provenance": {"rulesetSha256": "a" * 64, "inputSha256": "b" * 64}}
        doc = build_sarif(self.risk, meta=meta)
        props = doc["runs"][0]["properties"]
        self.assertEqual(props["rulesetSha256"], "a" * 64)
        self.assertEqual(props["inputSha256"], "b" * 64)

    def test_fixed_board_zero_results(self):
        doc = build_sarif(self.fixed)
        self.assertEqual(doc["runs"][0]["results"], [])
        self.assertEqual(doc["runs"][0]["properties"]["summary"]["total"], 0)

    def test_no_absolute_windows_paths(self):
        doc = build_sarif(self.risk, meta={"command": "D:/bmsdou/repo/run x"})
        blob = json.dumps(doc, ensure_ascii=False)
        self.assertNotIn("D:\\", blob)
        self.assertNotIn("D:/bmsdou", blob)

    def test_json_serializable(self):
        doc = build_sarif(self.risk, meta={"command": "python -m bmsdou review"})
        text = json.dumps(doc, ensure_ascii=False, indent=2)
        self.assertGreater(len(text), 1000)
        json.loads(text)


if __name__ == "__main__":
    unittest.main()
