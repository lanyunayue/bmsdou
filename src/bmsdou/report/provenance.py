# -*- coding: utf-8 -*-
"""阶段 5 打磨 · 报告自证（provenance）。

报告要能被别人复算，光有「生成时间」不够。这里补三样东西：

  * 工具版本      —— 哪一版代码出的报告
  * 规则集指纹    —— 规则源码 + 器件库 + 阈值配置的整体 sha256
  * 输入指纹      —— 被审查的那份数据文件的 sha256

再加一条交付纪律：报告里出现的路径一律脱敏，不把构建机的绝对路径、盘符带出去。
"""
from __future__ import annotations

import hashlib
import os
import re
from typing import Any, Iterable, Optional

from .. import __version__

# 规则集指纹覆盖范围：规则源码、器件库、阈值配置。改了任何一处，指纹就会变。
_RULESET_GLOBS = (("rules", ".py"), ("rules", ".yaml"), ("rules", ".yml"))


def _package_root() -> str:
    """规则包根目录（`src/bmsdou`），本文件在 `report/` 下一层。"""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _iter_files(root: str, suffix: str) -> Iterable[str]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for name in sorted(filenames):
            if name.endswith(suffix):
                yield os.path.join(dirpath, name)


def ruleset_digest(package_root: Optional[str] = None) -> str:
    """规则集指纹：对规则包的源码与配置做稳定序哈希（相对路径 + 内容）。"""
    root = package_root or _package_root()
    h = hashlib.sha256()
    files: list[str] = []
    for sub, suffix in _RULESET_GLOBS:
        files.extend(_iter_files(os.path.join(root, sub), suffix))
    for path in sorted(set(files)):
        rel = os.path.relpath(path, root).replace("\\", "/")
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        with open(path, "rb") as f:
            h.update(f.read())
        h.update(b"\0")
    return h.hexdigest()


def file_digest(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def public_path(path: str, cwd: Optional[str] = None) -> str:
    """脱敏：优先相对路径；仍为绝对路径时只保留末两段，绝不外带盘符/用户名。"""
    if not path:
        return ""
    base = cwd or os.getcwd()
    try:
        rel = os.path.relpath(os.path.abspath(path), base)
    except ValueError:          # 跨盘符
        rel = path
    rel = rel.replace("\\", "/")
    if rel.startswith("../") or os.path.isabs(rel) or ":" in rel.split("/")[0]:
        parts = [p for p in rel.replace(":", "/").split("/") if p and p != ".."]
        return "/".join(parts[-2:]) if parts else "<input>"
    return rel


def build_provenance(input_path: str, command: str = "",
                     cwd: Optional[str] = None) -> dict[str, Any]:
    """组装进报告的溯源块。输入文件不存在时只记路径，不阻断出报告。"""
    digest = ""
    if input_path and os.path.isfile(input_path):
        digest = file_digest(input_path)
    return {
        "tool": "bmsdou",
        "version": __version__,
        "rulesetSha256": ruleset_digest(),
        "inputPath": public_path(input_path, cwd),
        "inputSha256": digest,
        "command": command,
    }


def short(digest: str, n: int = 12) -> str:
    return (digest or "")[:n]


# 兜底网：整段文本里出现本机绝对路径时统一脱敏（命令、备注、错误信息都可能带进来）。
# 盘符路径的正反两种斜杠都要拦：CLI/命令里常见 D:/... ，Explorer 里常见 D:\... 。
# 用负向前瞻排除 URL 协议（https:// 中的 "s://" 不能当盘符路径）。
_ABS_WIN = re.compile(r"[A-Za-z]:(?!//)[\\/][^\s`\"'|,;)]*")
_ABS_POSIX = re.compile(r"/(?:Users|home)/[^\s`\"'|,;)]*")


def scrub_paths(text: str, cwd: Optional[str] = None) -> str:
    """把文本里的绝对路径替换为脱敏形式，其余内容原样保留。"""
    if not text:
        return text

    def win(m: "re.Match[str]") -> str:
        return public_path(m.group(0), cwd)

    def posix(m: "re.Match[str]") -> str:
        parts = [p for p in m.group(0).split("/") if p]
        return "/".join(parts[-2:])

    return _ABS_POSIX.sub(posix, _ABS_WIN.sub(win, text))


def scrub_obj(node: Any, cwd: Optional[str] = None) -> Any:
    """递归脱敏结构化数据里的字符串（报告 JSON 走这条路）。"""
    if isinstance(node, dict):
        return {k: scrub_obj(v, cwd) for k, v in node.items()}
    if isinstance(node, list):
        return [scrub_obj(v, cwd) for v in node]
    if isinstance(node, str):
        return scrub_paths(node, cwd)
    return node
