# -*- coding: utf-8 -*-
"""回写幂等测试（阶段 4.1 遗留项）：连续 apply 第二次零变更。

用轻量 fake board 验证 classify_ops 的幂等分类纯函数：
  * 首次回写：当前型号 ≠ 目标 → 进待下发 ops；
  * 二次回写：当前型号 == 目标 → 跳过，记 already_target 的 no-op，不下发 replace；
  * 找不到位号 → 仍下发（primitiveId 空），由主流程记录失败，不吞上下文。
"""
import sys
import unittest
from types import SimpleNamespace

_HERE = __file__
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(_HERE)))
_SRC = os.path.join(_ROOT, "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from bmsdou.errors import ProjectNotFound  # noqa: E402
from bmsdou.fix.apply import classify_ops  # noqa: E402
from bmsdou.fix.plan import ChangeOp, FixPlan  # noqa: E402


class FakeBoard:
    def __init__(self, devices: dict[str, str]):
        self.devices = devices

    def component(self, ref: str):
        if ref not in self.devices:
            raise ProjectNotFound("无位号 %s" % ref)
        return SimpleNamespace(device_name=self.devices[ref],
                               primitive_id="pid-" + ref)


def _plan() -> FixPlan:
    p = FixPlan(board="bms-risk-board")
    p.ops = [
        ChangeOp("F01", "replace_part", "D1", "换 TVS", verified=True,
                 from_part="SMBJ12A", to_part="SMBJ16A"),
        ChangeOp("F02", "replace_part", "F1", "换 PPTC", verified=True,
                 from_part="MF-R050", to_part="MF-R060"),
        ChangeOp("F03", "manual", "U5", "改结构", verified=False),
    ]
    return p


class IdempotentTest(unittest.TestCase):
    def test_first_apply_dispatches_changes(self):
        board = FakeBoard({"D1": "SMBJ12A", "F1": "MF-R050"})
        ops, noops = classify_ops(_plan(), board)
        self.assertEqual([o["ref"] for o in ops], ["D1", "F1"])
        self.assertEqual(noops, [])
        self.assertEqual(ops[0]["primitiveId"], "pid-D1")

    def test_second_apply_is_noop_for_changed_refs(self):
        # 第一次回写后，D1/F1 已经是目标型号。
        board = FakeBoard({"D1": "SMBJ16A", "F1": "MF-R060"})
        ops, noops = classify_ops(_plan(), board)
        self.assertEqual(ops, [], "二次回写不应下发任何 replace")
        self.assertEqual([e.ref for e in noops], ["D1", "F1"])
        for e in noops:
            self.assertTrue(e.ok)
            self.assertEqual(e.note, "already_target")
            self.assertEqual(e.before, e.after)

    def test_partial_idempotent(self):
        # D1 已改、F1 未改：只下发 F1，D1 记 no-op。
        board = FakeBoard({"D1": "SMBJ16A", "F1": "MF-R050"})
        ops, noops = classify_ops(_plan(), board)
        self.assertEqual([o["ref"] for o in ops], ["F1"])
        self.assertEqual([e.ref for e in noops], ["D1"])

    def test_missing_ref_still_dispatched(self):
        # 位号缺失仍下发（primitiveId 空），交给主流程记失败，不能被幂等吞掉。
        board = FakeBoard({"D1": "SMBJ12A"})
        ops, noops = classify_ops(_plan(), board)
        refs = {o["ref"]: o for o in ops}
        self.assertIn("F1", refs)
        self.assertEqual(refs["F1"]["primitiveId"], "")
        self.assertNotIn("F1", [e.ref for e in noops])

    def test_manual_ops_never_dispatched(self):
        board = FakeBoard({"D1": "SMBJ12A", "F1": "MF-R050"})
        ops, _ = classify_ops(_plan(), board)
        self.assertNotIn("U5", [o["ref"] for o in ops])

    def test_noop_serialization(self):
        board = FakeBoard({"D1": "SMBJ16A", "F1": "MF-R060"})
        _, noops = classify_ops(_plan(), board)
        d = noops[0].to_dict()
        self.assertEqual(d["note"], "already_target")
        self.assertEqual(d["before"], d["after"])


if __name__ == "__main__":
    unittest.main()
