# -*- coding: utf-8 -*-
"""阶段 2 解析层 · 异常分类体系。

解析层只抛本模块定义的异常，按「工程缺失 / 工程损坏 / 版本不容 / CLI 不可用 /
会话失效 / 超时 / 其它」分类，便于上层（Agent 调度与报告层）做优雅降级，
保证全链路异常输入零崩溃（验收指标 #8）。
"""
from __future__ import annotations

from typing import Any, Optional


class BmsdouError(RuntimeError):
    """解析层异常基类。

    :param code: 稳定错误码（报告与日志按此归类，不改文案只改描述）
    :param message: 人话说明
    :param context: 附加上下文（路径、命令、原始返回等），不参与判等
    """

    code: str = "BMSDOU_ERROR"

    def __init__(self, message: str, context: Optional[dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.context: dict[str, Any] = dict(context or {})

    def __str__(self) -> str:
        return "[%s] %s" % (self.code, self.message)

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "context": self.context}


class ProjectNotFound(BmsdouError):
    """工程文件 / 目录不存在（异常三件套之一：文件缺失）。"""

    code = "PROJECT_NOT_FOUND"


class ProjectCorrupted(BmsdouError):
    """工程文件不是合法 JSON，或结构与 .eprj3 / manifest 格式不符（异常三件套之二：工程损坏）。"""

    code = "PROJECT_CORRUPTED"


class VersionMismatch(BmsdouError):
    """客户端 / 工程版本与当前解析层期望的版本不容（异常三件套之三：版本不容）。"""

    code = "VERSION_MISMATCH"


class CliUnavailable(BmsdouError):
    """lceda-pro CLI 可执行文件不可达、调用返回空或非 JSON 信封。"""

    code = "CLI_UNAVAILABLE"


class CliTimeout(BmsdouError):
    """CLI 调用超过约定时限。"""

    code = "CLI_TIMEOUT"


class SessionLost(BmsdouError):
    """CLI 会话已失效 / 找不到对应工程会话。"""

    code = "SESSION_LOST"


class ParseFailure(BmsdouError):
    """在线回读或离线解析过程中业务字段解析失败（器件 / 网表 / 走线对不上）。"""

    code = "PARSE_FAILURE"
