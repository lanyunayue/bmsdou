# -*- coding: utf-8 -*-
"""CLI 封装单测：用 mock 进程信封验证握手与异常分类，不启动真实 EDA。"""
import json
import subprocess
import sys
import unittest
from unittest import mock

from bmsdou.cli.client import EdaClient
from bmsdou.errors import (
    CliUnavailable, CliTimeout, SessionLost, VersionMismatch, ParseFailure,
)


def _proc(stdout_obj=None, stdout_text="", returncode=0):
    class P:
        pass
    p = P()
    p.returncode = returncode
    p.stdout = (stdout_text if stdout_text else
                json.dumps(stdout_obj, ensure_ascii=False)).encode("utf-8")
    p.stderr = b""
    return p


def _seq(runs):
    """按调用顺序返回信封；runs 为列表，每项是 dict 信封或异常。"""
    state = {"i": 0}

    def fake_run(args, **kwargs):
        if state["i"] >= len(runs):
            return _proc({"ok": True, "value": {}})
        item = runs[state["i"]]
        state["i"] += 1
        if isinstance(item, Exception):
            raise item
        return _proc(item)

    return fake_run


class TestEdaClient(unittest.TestCase):
    def setUp(self):
        # 存在性检查需要一个真实存在的可执行文件；进程调用本身被 mock 隔离。
        self.client = EdaClient(exe=sys.executable)

    def test_handshake_ok(self):
        runs = [
            {"ok": True, "value": {"sessionId": "s1"}},
            {"ok": True, "value": {"connected": True, "versionMatch": True,
                                   "bridgeVersion": "4.1.126.e878aa07"}},
            {"ok": True, "value": {"mode": "HALF_OFFLINE"}},
        ]
        with mock.patch("subprocess.run", side_effect=_seq(runs)):
            cap = self.client.handshake()
        self.assertTrue(cap.connected)
        self.assertTrue(cap.version_match)
        self.assertEqual(cap.session_id, "s1")
        self.assertEqual(cap.mode, "HALF_OFFLINE")

    def test_handshake_version_mismatch(self):
        runs = [
            {"ok": True, "value": {"sessionId": "s1"}},
            {"ok": True, "value": {"connected": True, "versionMatch": False,
                                   "bridgeVersion": "4.1.105"}},
        ]
        with mock.patch("subprocess.run", side_effect=_seq(runs)):
            with self.assertRaises(VersionMismatch):
                self.client.handshake()

    def test_handshake_not_connected(self):
        runs = [
            {"ok": True, "value": {"sessionId": "s1"}},
            {"ok": True, "value": {"connected": False, "versionMatch": False}},
        ]
        with mock.patch("subprocess.run", side_effect=_seq(runs)):
            with self.assertRaises(CliUnavailable):
                self.client.handshake()

    def test_timeout(self):
        with mock.patch("subprocess.run",
                        side_effect=subprocess.TimeoutExpired("lceda-pro", 10)):
            with self.assertRaises(CliTimeout):
                self.client.invoke("s1", code="return true;")

    def test_empty_output(self):
        with mock.patch("subprocess.run", return_value=_proc(stdout_text="")):
            with self.assertRaises(CliUnavailable):
                self.client.doc("api")

    def test_non_json(self):
        with mock.patch("subprocess.run", return_value=_proc(stdout_text="hello world")):
            with self.assertRaises(CliUnavailable):
                self.client.doc("api")

    def test_session_error_code(self):
        runs = [{"ok": False, "error": {"code": "SESSION_NOT_FOUND", "message": "session gone"}}]
        with mock.patch("subprocess.run", side_effect=_seq(runs)):
            with self.assertRaises(SessionLost):
                self.client.session_list()

    def test_version_error_code(self):
        runs = [{"ok": False, "error": {"code": "VERSION_INCOMPATIBLE", "message": "bad"}}]
        with mock.patch("subprocess.run", side_effect=_seq(runs)):
            with self.assertRaises(VersionMismatch):
                self.client.session_list()

    def test_invoke_requires_payload(self):
        with self.assertRaises(ParseFailure):
            self.client.invoke("s1")

    def test_find_session_match(self):
        sess = [
            {"sessionId": "a", "status": "alive", "path": "D:/bmsdou/repo/boards/x.eprj3"},
            {"sessionId": "b", "status": "dead", "path": "D:/bmsdou/repo/boards/y.eprj3"},
        ]
        runs = [{"ok": True, "value": sess}, {"ok": True, "value": sess}]
        with mock.patch("subprocess.run", side_effect=_seq(runs)):
            sid = self.client.find_session("D:\\bmsdou\\repo\\boards\\x.eprj3")
            self.assertEqual(sid, "a")
            self.assertIsNone(self.client.find_session("D:/bmsdou/repo/boards/y.eprj3"))

    def test_missing_exe(self):
        c = EdaClient(exe="C:/nope/missing.exe")
        with self.assertRaises(CliUnavailable):
            c.doc("api")


if __name__ == "__main__":
    unittest.main()
