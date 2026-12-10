# -*- coding: utf-8 -*-
"""在线回读解析单测：mock client 信封 -> Board 模型，验证网表归集与器件组装。"""
import json
import unittest

from bmsdou.parser.schematic import read_board_online, _netlist_to_nets
from bmsdou.errors import ParseFailure


class FakeClient:
    """按 JS 源码特征返回预置信封。"""

    def __init__(self, components, netlist, wires):
        self._components = components
        self._netlist = netlist
        self._wires = wires

    def invoke_js(self, session, source, args=None, timeout=180):
        if "PrimitiveComponent.getAll" in source:
            return {"ok": True, "components": self._components}
        if "getNetlist" in source:
            return {"ok": True, "netlist": self._netlist}
        if "PrimitiveWire.getAll" in source:
            return {"ok": True, "wires": self._wires}
        return {"ok": False, "error": "unknown js"}


COMPONENTS = {
    "pid1": {
        "designator": "R1", "deviceName": "res-10k",
        "x": 140, "y": 730, "rotation": 180, "mirror": False,
        "props": {"libraryUuid": "lib-uuid"},
        "pins": {"1": {"pinId": "pid1-e1", "x": 10, "y": 20, "side": "left", "name": "1"},
                 "2": {"pinId": "pid1-e2", "x": 30, "y": 20, "side": "right", "name": "2"}},
    }
}
NETLIST = {"components": {
    "gge1": {"props": {"Designator": "R1"},
             "pinInfoMap": {"1": {"net": "NET_A"}, "2": {"net": "NET_B"}}},
}}
NETLIST_TEXT = json.dumps(NETLIST)
WIRES = [{"net": "NET_A", "id": "w1"}, {"net": "NET_B", "id": "w2"}]


class TestOnlineParser(unittest.TestCase):
    def test_read_board_online(self):
        client = FakeClient(COMPONENTS, NETLIST, WIRES)
        board = read_board_online(
            client, "s1", project_id="pid", schematic="MAIN", page="P1",
            page_uuid="u", page_w=1170, page_h=825)
        self.assertEqual(len(board.components), 1)
        self.assertEqual(board.components[0].ref, "R1")
        comp = board.components[0]
        self.assertEqual((comp.x, comp.y), (140, 730))
        self.assertEqual(comp.rotation, 180)
        self.assertEqual(len(board.nets), 2)
        self.assertEqual(board.pin_owner("R1", "1"), "NET_A")
        self.assertEqual(board.pin_owner("R1", "2"), "NET_B")
        self.assertEqual(len(board.wires), 2)
        self.assertEqual(board.verify["source"], "online")

    def test_netlist_to_nets(self):
        nets, pin_net = _netlist_to_nets(NETLIST)
        self.assertEqual({n.name for n in nets}, {"NET_A", "NET_B"})
        self.assertEqual(pin_net["R1"]["1"], "NET_A")

    def test_empty_net_name_skipped(self):
        nl = {"components": {"gge1": {"props": {"Designator": "R1"},
              "pinInfoMap": {"1": {"net": "NET_A"}, "2": {"net": ""}}}}}
        nets, pin_net = _netlist_to_nets(nl)
        self.assertEqual([n.name for n in nets], ["NET_A"])
        self.assertNotIn("2", pin_net["R1"])

    def test_netlist_string_compatible(self):
        nets, pin_net = _netlist_to_nets(NETLIST_TEXT)
        self.assertEqual({n.name for n in nets}, {"NET_A", "NET_B"})
        self.assertEqual(pin_net["R1"]["2"], "NET_B")

    def test_empty_components_raises(self):
        client = FakeClient({}, NETLIST, WIRES)
        with self.assertRaises(ParseFailure):
            read_board_online(client, "s1", project_id="p", schematic="MAIN",
                              page="P1", page_uuid="u", page_w=1170, page_h=825)

    def test_component_read_failure(self):
        client = FakeClient({}, NETLIST, WIRES)
        # 覆盖成失败信封
        client.invoke_js = lambda *a, **k: {"ok": False, "error": "boom"}
        with self.assertRaises(ParseFailure):
            read_board_online(client, "s1", project_id="p", schematic="MAIN",
                              page="P1", page_uuid="u", page_w=1170, page_h=825)


if __name__ == "__main__":
    unittest.main()
