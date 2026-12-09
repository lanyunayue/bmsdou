# -*- coding: utf-8 -*-
"""模型层单测：构造、校验、序列化往返。"""
import unittest

from bmsdou.models import Board, Component, Net, NetPin, Pin, Point, Wire
from bmsdou.errors import ParseFailure


class TestModels(unittest.TestCase):
    def test_point_from_pair(self):
        p = Point.from_pair([12.5, -3])
        self.assertEqual((p.x, p.y), (12.5, -3))
        self.assertEqual(p.as_pair(), [12.5, -3])

    def test_point_bad_pair(self):
        with self.assertRaises(ParseFailure):
            Point.from_pair([1])

    def test_pin_side_validated(self):
        Pin("1", "VCC", "left", 0, 0)
        with self.assertRaises(ParseFailure):
            Pin("1", "VCC", "diagonal", 0, 0)

    def test_component_ref_required(self):
        with self.assertRaises(ParseFailure):
            Component(ref="", device_name="X", x=0, y=0)

    def test_component_pins_must_be_pin(self):
        with self.assertRaises(ParseFailure):
            Component(ref="U1", device_name="X", x=0, y=0, pins={"1": "not-a-pin"})

    def test_net_pin_roundtrip(self):
        np = NetPin.from_pair(["R1", "2"])
        self.assertEqual(np.as_pair(), ["R1", "2"])
        with self.assertRaises(ParseFailure):
            NetPin.from_pair(["R1"])

    def test_board_index_queries(self):
        board = Board(
            name="t", schematic="MAIN", page="P1", page_uuid="u", page_w=1170, page_h=825,
            components=[Component(ref="R1", device_name="res", x=0, y=0)],
            nets=[Net(name="NET1", pins=[NetPin("R1", "1")])],
        )
        self.assertEqual(board.component("R1").device_name, "res")
        self.assertEqual(board.net("NET1").pins[0].ref, "R1")
        self.assertEqual(board.pin_owner("R1", "1"), "NET1")
        self.assertIsNone(board.pin_owner("R1", "2"))
        with self.assertRaises(ParseFailure):
            board.component("NOPE")

    def test_board_to_dict(self):
        board = Board(
            name="t", schematic="MAIN", page="P1", page_uuid="u", page_w=1170, page_h=825,
            components=[Component(ref="C1", device_name="cap", x=10, y=20,
                                  pins={"1": Pin("1", "1", "right", 12, 20)})],
            nets=[Net(name="BAT+", pins=[NetPin("C1", "1")])],
            wires=[Wire(kind="stub", owner="BAT+", line=[Point(12, 20), Point(42, 20)])],
        )
        d = board.to_dict()
        self.assertEqual(d["components"][0]["ref"], "C1")
        self.assertEqual(d["nets"][0]["pins"], [["C1", "1"]])
        self.assertEqual(d["wires"][0]["line"], [[12, 20], [42, 20]])


if __name__ == "__main__":
    unittest.main()
