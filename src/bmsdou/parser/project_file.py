# -*- coding: utf-8 -*-
"""阶段 2 解析层 · 离线工程索引解析（.eprj3）。

.eprj3 是工程索引文件（JSON）：记录工程名、板 / 原理图 / 图页 / PCB / 面板清单与
默认图页。图页明细（器件 / 走线）在 `sch/<原理图>/<图页>.esch2` 与在线回读里。

异常三件套在本模块落地：
  * 文件 / 目录缺失        -> ProjectNotFound
  * JSON 损坏或结构不符    -> ProjectCorrupted
  * 版本不容（预留字段）   -> VersionMismatch
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Optional

from ..errors import ProjectCorrupted, ProjectNotFound, VersionMismatch

REQUIRED_PROFILE_KEYS = ("boards", "schematics", "sheets")


@dataclass
class ProjectMeta:
    """工程索引事实。"""

    path: str
    name: str
    project_id: str
    default_sheet: str = ""
    boards: dict[str, Any] = field(default_factory=dict)
    schematics: dict[str, Any] = field(default_factory=dict)
    sheets: dict[str, Any] = field(default_factory=dict)
    pcbs: dict[str, Any] = field(default_factory=dict)
    panels: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)

    def schematic_names(self) -> list[str]:
        return [v.get("name", "") for v in self.schematics.values()]

    def sheet_titles(self) -> list[str]:
        return [v.get("title", "") for v in self.sheets.values()]


def _read_json(path: str) -> dict[str, Any]:
    if not os.path.exists(path):
        raise ProjectNotFound("工程索引文件不存在: %s" % path, {"path": path})
    if os.path.isdir(path):
        raise ProjectNotFound("给定路径是目录而非 .eprj3 文件: %s" % path, {"path": path})
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        raise ProjectCorrupted("工程索引不是合法 JSON: %s" % e, {"path": path})
    if not isinstance(data, dict):
        raise ProjectCorrupted("工程索引顶层不是对象: %r" % type(data).__name__,
                               {"path": path})
    return data


def load_project_index(path: str) -> ProjectMeta:
    """解析 .eprj3 索引文件并做结构校验。"""
    data = _read_json(path)
    profile = data.get("profile")
    if not isinstance(profile, dict):
        raise ProjectCorrupted("工程索引缺少 profile 段", {"path": path, "keys": list(data.keys())})
    for key in REQUIRED_PROFILE_KEYS:
        if key not in profile:
            raise ProjectCorrupted("profile 缺少段: %s" % key, {"path": path})

    # 版本不容（预留）：工程索引若带版本字段且与期望主版本不符，按 VersionMismatch 上报。
    format_version = str(data.get("formatVersion") or data.get("editVersion") or "")
    if format_version and not format_version.startswith("4.1"):
        raise VersionMismatch("工程版本 %s 不在兼容主版本 4.1.x" % format_version,
                               {"path": path, "formatVersion": format_version})

    cfg = data.get("config") or {}
    return ProjectMeta(
        path=path.replace("\\", "/"),
        name=str(data.get("name") or ""),
        project_id=str(data.get("owner_uuid") or data.get("uuid") or ""),
        default_sheet=str((cfg.get("defaultSheet") or "")),
        boards=profile.get("boards") or {},
        schematics=profile.get("schematics") or {},
        sheets=profile.get("sheets") or {},
        pcbs=profile.get("pcbs") or {},
        panels=profile.get("panels") or {},
        raw=data,
    )


def resolve_schematic_dir(project_path: str, schematic: str) -> str:
    """返回原理图目录的预期路径（不做存在性断言，留给调用方按异常三件套处理）。"""
    root = os.path.dirname(project_path)
    return os.path.join(root, "sch", schematic)
