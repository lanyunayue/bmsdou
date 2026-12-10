# -*- coding: utf-8 -*-
"""阶段 4 · 报告层对外接口。"""
from __future__ import annotations

from .markdown import (
    MODULE_NAMES, SEVERITY_NAMES, load_json_report, render_markdown, write_reports,
)

__all__ = ["render_markdown", "write_reports", "load_json_report",
           "MODULE_NAMES", "SEVERITY_NAMES"]
