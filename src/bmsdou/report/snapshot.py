# -*- coding: utf-8 -*-
"""阶段 5 打磨 · 报告快照（防口径漂移）。

报告是这套东西的"合同"。规则口径、等级、证据行一旦被顺手改动，指标可能看起来
仍然漂亮，但合同已经偷偷换了版本。所以把双板报告的规范化结果存成快照，测试时
逐字段比对：**任何差异都必须显式更新快照**才算数。

快照只存"结论性内容"：结论、证据、簇、调度日志、统计。生成时间、指纹这类每次
都会变的东西不进快照，否则天天红。
"""
from __future__ import annotations

import json
import os
from typing import Any

# 每次生成都会变、与判定无关的字段
VOLATILE_KEYS = ("provenance", "generatedAt", "generated_at")


def normalize(data: dict[str, Any]) -> dict[str, Any]:
    """去掉易变字段，保留可比较的判定内容。"""
    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: walk(v) for k, v in node.items() if k not in VOLATILE_KEYS}
        if isinstance(node, list):
            return [walk(v) for v in node]
        if isinstance(node, str):
            return node.replace("\\", "/")
        return node

    return walk(data)


def diff(expected: Any, actual: Any, path: str = "") -> list[str]:
    """逐字段比对，返回人读差异列表（最多调用方截断）。"""
    out: list[str] = []
    if type(expected) is not type(actual) and not (
            isinstance(expected, (int, float)) and isinstance(actual, (int, float))):
        out.append("%s: 类型 %s → %s" % (path or "<root>",
                                        type(expected).__name__, type(actual).__name__))
        return out
    if isinstance(expected, dict):
        for key in sorted(set(expected) | set(actual)):
            sub = "%s.%s" % (path, key) if path else key
            if key not in expected:
                out.append("%s: 新增 %r" % (sub, actual[key]))
            elif key not in actual:
                out.append("%s: 缺失（原为 %r）" % (sub, expected[key]))
            else:
                out.extend(diff(expected[key], actual[key], sub))
        return out
    if isinstance(expected, list):
        if len(expected) != len(actual):
            out.append("%s: 长度 %d → %d" % (path, len(expected), len(actual)))
        for idx in range(min(len(expected), len(actual))):
            out.extend(diff(expected[idx], actual[idx], "%s[%d]" % (path, idx)))
        return out
    if expected != actual:
        out.append("%s: %r → %r" % (path, expected, actual))
    return out


def load(path: str) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save(path: str, data: dict[str, Any]) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return path
