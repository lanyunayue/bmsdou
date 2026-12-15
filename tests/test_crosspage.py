# -*- coding: utf-8 -*-
"""跨页网表鲁棒性单测（第三方 EthBridge 工程暴露的真实缺陷）。

多页原理图回读单页时，网表里会出现别页器件的位号；规则层遍历网表时若假定
"每个位号都在本页器件清单里"，就会抛 ParseFailure 把整板审查打断。
本测试往网表里注入一个不存在的器件位号，断言全链路不崩且不产出假结论。
"""
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_SRC = os.path.join(_ROOT, "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from bmsdou.agent.review import build_review  # noqa: E402
from bmsdou.models import NetPin  # noqa: E402
from bmsdou.parser.manifest import parse_manifest  # noqa: E402
from bmsdou.rules.config import RuleConfig  # noqa: E402

CFG = os.path.join(_ROOT, "src", "bmsdou", "rules", "config.yaml")
RISK = os.path.join(_ROOT, "boards", "bms-risk-board", "ground-truth-manifest.json")
PRACTICE = os.path.join(_ROOT, "boards", "555-practice", "555-practice.manifest.json")


class CrossPageTest(unittest.TestCase):
    def _inject(self, path):
        board = parse_manifest(path)
        for n in board.nets:
            n.pins.append(NetPin("U99", "1"))
        return board

    def test_find_component_returns_none_for_unknown_ref(self):
        board = parse_manifest(RISK)
        self.assertIsNone(board.find_component("U99"))
        self.assertIsNotNone(board.find_component(board.components[0].ref))

    def test_phantom_ref_in_netlist_does_not_crash_risk_board(self):
        board = self._inject(RISK)
        res = build_review(board, config=RuleConfig.load(CFG), command="test")
        s = res.summary()
        self.assertGreater(s["total"], 0)
        for item in res.located:
            for ev in item.finding.evidences:
                self.assertNotEqual(ev.ref, "U99")

    def test_phantom_ref_in_netlist_does_not_crash_practice_board(self):
        board = self._inject(PRACTICE)
        res = build_review(board, config=RuleConfig.load(CFG), command="test")
        self.assertEqual(res.summary()["total"], 0)


if __name__ == "__main__":
    unittest.main()
