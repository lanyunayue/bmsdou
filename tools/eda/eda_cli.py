# -*- coding: utf-8 -*-
"""嘉立创EDA专业版命令行客户端封装（内部工具）。

约定：
- 所有命令返回统一 JSON 信封，先看顶层 ok；
- invoke 的 ok=true 只代表 JS 跑完，业务成败由 JS 自行 return {ok:false,error} 表达；
- 生成的 JS 一律走 --code-file，避免 Windows 命令行 32KB 长度限制。
"""
import json
import os
import subprocess
import tempfile

EXE = "C:/Users/PC/AppData/Local/Programs/lceda-pro/lceda-pro.exe"


class EdaError(RuntimeError):
    pass


class Eda(object):
    def __init__(self, exe=EXE):
        self.exe = exe

    # ---------- 底层 ----------
    def run_raw(self, args, timeout=300):
        """跑命令并返回解析后的信封（不因 ok=false 抛异常）。"""
        p = subprocess.run([self.exe] + list(args), capture_output=True, timeout=timeout)
        out = p.stdout.decode("utf-8", "replace")
        lines = [ln for ln in out.splitlines()
                 if "WSALookupServiceBegin" not in ln and ln.strip()]
        txt = "\n".join(lines).strip()
        if not txt:
            err = p.stderr.decode("utf-8", "replace")[:600]
            raise EdaError("empty output rc=%s stderr=%s" % (p.returncode, err))
        try:
            return json.loads(txt)
        except Exception:
            raise EdaError("non-JSON output rc=%s: %s" % (p.returncode, txt[:1200]))

    def run(self, args, timeout=300):
        data = self.run_raw(args, timeout=timeout)
        if not data.get("ok"):
            raise EdaError("CLI error: %s" % json.dumps(data.get("error"), ensure_ascii=False)[:1200])
        return data

    # ---------- 会话 ----------
    def open(self, path=None, headless=True):
        args = ["open"]
        if path:
            args += ["--path", path]
        args += ["--headless", "true" if headless else "false"]
        v = self.run(args, timeout=300)["value"]
        if isinstance(v, dict):
            return v.get("sessionId") or v.get("id")
        return v

    def session_list(self):
        return self.run(["session", "list"], timeout=60)["value"]

    def find_session(self, path):
        """按工程路径找已打开的会话，找不到返回 None。"""
        want = path.replace("\\", "/").lower().rstrip("/")
        for s in self.session_list():
            if s.get("status") != "alive":
                continue
            p = (s.get("path") or "").replace("\\", "/").lower().rstrip("/")
            if p and p == want:
                return s.get("sessionId")
        return None

    def session_close(self, sid, destroy=False):
        args = ["session", "close", "--session", sid]
        if destroy:
            args += ["--destroy"]
        return self.run_raw(args, timeout=120)

    # ---------- 调用 ----------
    def invoke(self, session, code=None, code_file=None, args=None, timeout=180):
        """timeout 单位为秒（内部换算成 CLI 要求的毫秒）。"""
        a = ["invoke", "--session", session, "--ext-uuid", "eda",
             "--timeout", str(int(timeout * 1000))]
        if code_file:
            a += ["--code-file", code_file]
        elif code is not None:
            a += ["--code", code]
        else:
            raise EdaError("invoke 需要 code 或 code_file")
        if args is not None:
            a += ["--args", json.dumps(args, ensure_ascii=False)]
        return self.run(a, timeout=timeout + 90)["value"]

    def invoke_js(self, session, source, args=None, timeout=180):
        """把 JS 源写到临时文件再调用，返回 value。"""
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

    # ---------- 参考 / 校验 ----------
    def doc(self, kind="api", class_name=None, method_name=None, search=None):
        a = ["doc", kind]
        if class_name:
            a += ["--class-name", class_name]
        if method_name:
            a += ["--method-name", method_name]
        if search:
            a += ["--search", search]
        return self.run(a, timeout=120)["value"]

    def format_validate(self, file_path, lenient=False):
        a = ["format", "validate", "--file", file_path.replace("\\", "/")]
        if lenient:
            a += ["--lenient", "true"]
        return self.run_raw(a, timeout=180)
