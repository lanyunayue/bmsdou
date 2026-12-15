# -*- coding: utf-8 -*-
"""异常输入零崩溃（验收项 #8）端到端测试。

覆盖三类入口：
  * CLI 前置校验：不存在 / 损坏 / 空 manifest / 未知扩展名，必须在碰 CLI 前
    就归类为 BmsdouError 子类，绝不冒出裸 traceback；
  * 进程级：直接调 main()，断言返回稳定退出码、stderr 是分类后的错误而非栈；
  * 版本握手 note：补丁号差异不报"主版本不一致"，主/次版本差异才报。
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from bmsdou.cli.client import EXPECTED_BRIDGE, EdaClient, _minor_series
from bmsdou.cli.main import _load, build_parser, main
from bmsdou.errors import (
    BmsdouError, ParseFailure, ProjectCorrupted, ProjectNotFound,
)


def _fake_runner(runs):
    state = {"i": 0}

    def fake(args, **kwargs):
        item = runs[state["i"]] if state["i"] < len(runs) else {"ok": True, "value": {}}
        state["i"] += 1

        class P:
            pass

        p = P()
        p.returncode = 0
        p.stdout = json.dumps(item, ensure_ascii=False).encode("utf-8")
        p.stderr = b""
        return p

    return fake


class InputValidationTest(unittest.TestCase):
    def test_missing_eprj3_is_project_not_found(self):
        with self.assertRaises(ProjectNotFound):
            _load("C:/definitely/not/here/board.eprj3")

    def test_missing_manifest_is_project_not_found(self):
        with self.assertRaises(ProjectNotFound):
            _load("C:/definitely/not/here/board.manifest.json")

    def test_unsupported_extension_is_bmsdou_error(self):
        fd, path = tempfile.mkstemp(suffix=".txt")
        os.close(fd)
        try:
            with self.assertRaises(BmsdouError) as cm:
                _load(path)
            self.assertNotIsInstance(cm.exception, ProjectNotFound)
        finally:
            os.remove(path)

    def test_corrupt_manifest_is_project_corrupted(self):
        fd, path = tempfile.mkstemp(suffix=".manifest.json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("{ not valid json")
        try:
            with self.assertRaises(ProjectCorrupted):
                _load(path)
        finally:
            os.remove(path)

    def test_empty_manifest_is_parse_failure(self):
        fd, path = tempfile.mkstemp(suffix=".manifest.json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"risks": [], "components": [], "nets": []}, f)
        try:
            with self.assertRaises(ParseFailure):
                _load(path)
        finally:
            os.remove(path)


class ProcessLevelTest(unittest.TestCase):
    """直接跑 CLI 主入口，确认异常被吞成分类错误而非裸栈。"""

    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_missing_file_clean_exit(self):
        code, out, err = self._run(
            ["review", "C:/definitely/not/here/board.manifest.json"])
        self.assertEqual(code, 1)
        self.assertIn("PROJECT_NOT_FOUND", err)
        self.assertNotIn("Traceback", err)

    def test_corrupt_manifest_clean_exit(self):
        fd, path = tempfile.mkstemp(suffix=".manifest.json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("{ broken")
        try:
            code, out, err = self._run(["review", path])
            self.assertEqual(code, 1)
            self.assertIn("PROJECT_CORRUPTED", err)
            self.assertNotIn("Traceback", err)
        finally:
            os.remove(path)


class VersionNoteTest(unittest.TestCase):
    def test_minor_series_helper(self):
        self.assertEqual(_minor_series("4.1.128.eafc08c8"), "4.1")
        self.assertEqual(_minor_series(EXPECTED_BRIDGE), "4.1")
        self.assertEqual(_minor_series("5.0.1"), "5.0")

    def _handshake_notes(self, bridge):
        client = EdaClient(exe=sys.executable)
        runs = [
            {"ok": True, "value": {"sessionId": "s1"}},
            {"ok": True, "value": {"connected": True, "versionMatch": True,
                                   "bridgeVersion": bridge}},
            {"ok": True, "value": {"mode": "HALF_OFFLINE"}},
        ]
        with mock.patch("subprocess.run", side_effect=_fake_runner(runs)):
            cap = client.handshake()
        return cap.notes

    def test_patch_difference_no_false_warning(self):
        notes = self._handshake_notes("4.1.128.eafc08c8")
        self.assertEqual(notes, [], "补丁号差异不应报兼容 note：%s" % notes)

    def test_minor_difference_does_warn(self):
        notes = self._handshake_notes("4.2.0.abcdef")
        self.assertTrue(notes)
        self.assertIn("4.2", notes[0])
        self.assertIn("4.1", notes[0])


if __name__ == "__main__":
    unittest.main()
