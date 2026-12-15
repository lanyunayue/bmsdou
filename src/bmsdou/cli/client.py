# -*- coding: utf-8 -*-
"""阶段 2 解析层 · lceda-pro CLI 封装（版本握手 / 超时 / 降级上报）。

与阶段 1 `tools/eda/eda_cli.py` 的关系：阶段 1 脚本保持原样可跑；本模块是面向
解析层的新封装，在同一 CLI 信封协议上补三件事：

  1. 版本握手：`doctor` 读 bridgeVersion / versionMatch / connected，`mode query` 读离线模式；
  2. 异常分类：把空输出、非 JSON、超时、版本不容、会话失效分别映射到 `errors.py`；
  3. 降级上报：握手失败时返回结构化能力报告，而不是裸抛栈，供上层优雅降级。

CLI 协议（沿用阶段 1 实测口径）：所有命令返回统一 JSON 信封，先看顶层 `ok`；
`ok=true` 只代表 JS 跑完，业务成败由 JS 自行 `return {ok:false,error}` 表达。
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import Any, Optional

from ..errors import (
    CliTimeout, CliUnavailable, ParseFailure, SessionLost, VersionMismatch,
)

DEFAULT_EXE = "C:/Users/PC/AppData/Local/Programs/lceda-pro/lceda-pro.exe"
EXPECTED_BRIDGE = "4.1.126"
NOISE_MARKER = "WSALookupServiceBegin"


def _minor_series(version: str) -> str:
    """取版本的主.次两段（如 4.1.128.eafc08c8 → 4.1），忽略补丁号。

    握手 note 只在主/次版本线与期望不一致时提示；补丁号差异属于正常兼容范围，
    不应报"主版本不一致"误导现场工程师。
    """
    return ".".join(str(version or "").split(".")[:2])


@dataclass
class Capability:
    """握手结果（降级上报用的结构化事实）。"""

    connected: bool
    version_match: bool
    bridge_version: str = ""
    mode: str = ""
    session_id: str = ""
    notes: list[str] = field(default_factory=list)


class EdaClient:
    """CLI 会话封装。所有方法在 CLI 不可用时抛 `BmsdouError` 子类，不抛裸 subprocess 异常。"""

    def __init__(self, exe: str = DEFAULT_EXE, timeout: int = 180):
        self.exe = exe
        self.timeout = timeout
        self.session: Optional[str] = None

    # ------------------------------------------------------------------ 底层
    def _run(self, args: list[str], timeout: Optional[int] = None) -> dict[str, Any]:
        if not os.path.isfile(self.exe):
            raise CliUnavailable("CLI 可执行文件不存在: %s" % self.exe,
                                 {"exe": self.exe})
        try:
            p = subprocess.run(
                [self.exe] + args, capture_output=True,
                timeout=timeout or self.timeout,
            )
        except subprocess.TimeoutExpired:
            raise CliTimeout("CLI 调用超时: %s" % " ".join(args),
                             {"args": args, "timeout": timeout or self.timeout})
        except OSError as e:
            raise CliUnavailable("CLI 进程启动失败: %s" % e, {"args": args})

        out = p.stdout.decode("utf-8", "replace")
        lines = [ln for ln in out.splitlines()
                 if NOISE_MARKER not in ln and ln.strip()]
        txt = "\n".join(lines).strip()
        if not txt:
            err = p.stderr.decode("utf-8", "replace")[:600]
            raise CliUnavailable("CLI 返回空输出 (rc=%s)" % p.returncode,
                                 {"stderr": err, "args": args})
        try:
            data = json.loads(txt)
        except json.JSONDecodeError:
            raise CliUnavailable("CLI 返回非 JSON: %s" % txt[:200], {"args": args})
        if not isinstance(data, dict):
            raise CliUnavailable("CLI 信封结构异常: %r" % type(data).__name__)
        if data.get("ok") is False:
            self._raise_business_error(data.get("error"), args)
        return data

    @staticmethod
    def _raise_business_error(error: Any, args: list[str]) -> None:
        if isinstance(error, dict):
            code = str(error.get("code") or "")
            msg = str(error.get("message") or error)
        else:
            code, msg = "", str(error)
        blob = "%s %s" % (code, msg)
        ctx = {"args": args, "error_code": code}
        if "VERSION" in code or "version" in msg:
            raise VersionMismatch(msg, ctx)
        if "SESSION" in code or "session" in msg.lower():
            raise SessionLost(msg, ctx)
        raise CliUnavailable(msg, ctx)

    # ------------------------------------------------------------------ 会话
    def open(self, path: Optional[str] = None, headless: bool = True) -> str:
        args: list[str] = ["open"]
        if path:
            args += ["--path", path]
        args += ["--headless", "true" if headless else "false"]
        v = self._run(args, timeout=300)["value"]
        self.session = v.get("sessionId") or v.get("id") if isinstance(v, dict) else v
        return self.session or ""

    def session_list(self) -> list[dict[str, Any]]:
        return self._run(["session", "list"], timeout=60).get("value") or []

    def find_session(self, path: str) -> Optional[str]:
        want = path.replace("\\", "/").lower().rstrip("/")
        for s in self.session_list():
            if s.get("status") != "alive":
                continue
            p = (s.get("path") or "").replace("\\", "/").lower().rstrip("/")
            if p and p == want:
                return s.get("sessionId")
        return None

    def session_close(self, sid: str, destroy: bool = False) -> dict[str, Any]:
        args = ["session", "close", "--session", sid]
        if destroy:
            args += ["--destroy"]
        return self._run(args, timeout=120)

    def invoke(self, session: str, code: Optional[str] = None,
               code_file: Optional[str] = None, args: Optional[dict] = None,
               timeout: int = 180) -> Any:
        if code is None and code_file is None:
            raise ParseFailure("invoke 需要 code 或 code_file")
        a = ["invoke", "--session", session, "--ext-uuid", "eda",
             "--timeout", str(int(timeout * 1000))]
        if code_file:
            a += ["--code-file", code_file]
        elif code is not None:
            a += ["--code", code]
        if args is not None:
            a += ["--args", json.dumps(args, ensure_ascii=False)]
        return self._run(a, timeout=timeout + 90).get("value")

    def invoke_js(self, session: str, source: str, args: Optional[dict] = None,
                  timeout: int = 180) -> Any:
        fd, path = tempfile.mkstemp(prefix="bmsdou_eda_", suffix=".js")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(source)
            return self.invoke(session, code_file=path, args=args, timeout=timeout)
        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    # ------------------------------------------------------------------ 参考 / 校验
    def doc(self, kind: str = "api", class_name: Optional[str] = None,
            method_name: Optional[str] = None, search: Optional[str] = None) -> Any:
        a = ["doc", kind]
        if class_name:
            a += ["--class-name", class_name]
        if method_name:
            a += ["--method-name", method_name]
        if search:
            a += ["--search", search]
        return self._run(a, timeout=120).get("value")

    def format_validate(self, file_path: str) -> dict[str, Any]:
        return self._run(
            ["format", "validate", "--file", file_path.replace("\\", "/")],
            timeout=180,
        )

    # ------------------------------------------------------------------ 握手
    def handshake(self, path: Optional[str] = None) -> Capability:
        """启动无头会话并完成版本握手。

        成功返回 Capability；版本不容 / 连不上按异常分类抛出。
        调用方可在捕获 `BmsdouError` 后用 `capability_report` 做降级上报。
        """
        session = self.open(path)
        self.session = session
        doctor = self._run(["doctor"], timeout=60).get("value") or {}
        mode = ""
        try:
            mode = (self._run(["mode", "query"], timeout=60).get("value") or {})
            mode = mode.get("mode") if isinstance(mode, dict) else str(mode)
        except (CliUnavailable, CliTimeout):
            mode = ""

        connected = bool(doctor.get("connected"))
        version_match = bool(doctor.get("versionMatch"))
        bridge = str(doctor.get("bridgeVersion") or "")
        notes: list[str] = []

        if not connected:
            raise CliUnavailable("CLI 桥接未连接: %s" % json.dumps(doctor, ensure_ascii=False)[:200],
                                 {"doctor": doctor})
        if not version_match:
            raise VersionMismatch(
                "版本不容：bridge=%s 期望=%s" % (bridge, EXPECTED_BRIDGE),
                {"bridge": bridge, "expected": EXPECTED_BRIDGE, "doctor": doctor})
        if bridge and _minor_series(bridge) != _minor_series(EXPECTED_BRIDGE):
            notes.append("bridge 版本 %s 与期望 %s 主/次版本不一致，已按兼容模式继续"
                         % (bridge, EXPECTED_BRIDGE))

        return Capability(connected=True, version_match=True, bridge_version=bridge,
                         mode=str(mode), session_id=session, notes=notes)

    def stop(self) -> None:
        try:
            self._run(["stop"], timeout=60)
        except (CliUnavailable, CliTimeout, SessionLost):
            pass
