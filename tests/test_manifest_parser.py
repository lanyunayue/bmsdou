# -*- coding: utf-8 -*-
"""manifest 离线解析单测：解析结果与 manifest 原始计数一致。"""
import json
import os
import tempfile
import unittest

from bmsdou.parser.manifest import parse_manifest
from bmsdou.errors import ProjectCorrupted
from conftest import RISK_DIR, FIXED_DIR


def _manifest(board_dir: str) -> str:
    return os.path.join(board_dir, "ground-truth-manifest.json")


class TestManifestParser(unittest.TestCase):
    def _check(self, board_dir: str, expect_comps: int, expect_nets: int, expect_wires: int):
        with open(_manifest(board_dir), encoding="utf-8") as f:
            raw = json.load(f)
        board = parse_manifest(_manifest(board_dir))
        self.assertEqual(len(board.components), len(raw["components"]))
        self.assertEqual(len(board.nets), len(raw["nets"]))
        self.assertEqual(len(board.wires), len(raw["wires"]))
        self.assertEqual(len(board.components), expect_comps)
        self.assertEqual(len(board.nets), expect_nets)
        self.assertEqual(len(board.wires), expect_wires)
        # 位号集合一致
        self.assertEqual(set(board.component_refs()),
                         {c["ref"] for c in raw["components"]})
        # 网络名一致
        self.assertEqual(set(board.net_names()), {n["name"] for n in raw["nets"]})
        return board

    def test_risk_board(self):
        board = self._check(RISK_DIR, 27, 19, 85)
        # 抽样核对一条器件的引脚坐标
        r1 = board.component("J1")
        self.assertEqual(r1.device_name, "KF301R-5.0-2P")
        self.assertIn("1", r1.pins)

    def test_fixed_board(self):
        self._check(FIXED_DIR, 52, 40, 153)

    def test_component_missing_ref_raises(self):
        bad = {"board": "x", "components": [{"deviceName": "R"}], "nets": []}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(bad, f)
            path = f.name
        try:
            with self.assertRaises(ProjectCorrupted):
                parse_manifest(path)
        finally:
            os.remove(path)

    def test_pin_owner_consistency(self):
        board = parse_manifest(_manifest(RISK_DIR))
        for net in board.nets:
            for pin in net.pins:
                self.assertEqual(board.pin_owner(pin.ref, pin.num), net.name)


if __name__ == "__main__":
    unittest.main()
