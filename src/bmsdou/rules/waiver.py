# -*- coding: utf-8 -*-
"""阶段 5 打磨 · 工程豁免（waiver）。

工程现场一定会遇到「这条我认了，别每次都报」。成熟工具的做法不是把规则删掉，
而是把它变成一条**可追溯的豁免记录**：写清责任人和到期日，到期自动失效。

所以我们设一档 `waiver`，纪律边界同时收紧：

  * 必须指定位号 —— 只写规则 ID 等于关规则，直接拒；
  * 必须写理由、责任人、到期日 —— 不接受永久豁免，不写到期的拒；
  * **高危结论与安全关键模块（高压隔离）不允许豁免**，越权尝试一律拒绝并留痕；
  * 被豁免的结论**仍然出现在报告与统计里**，不会凭空消失，指标也不因此变好看。
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

from .registry import RuleDescriptor

ACTIVE = "active"
EXPIRED = "expired"


@dataclass
class Waiver:
    rule_id: str
    ref: str
    reason: str
    owner: str
    expires: str
    ticket: str = ""
    status: str = ACTIVE

    @property
    def key(self) -> tuple[str, str]:
        return (self.rule_id, self.ref)

    def to_dict(self) -> dict[str, Any]:
        out = {
            "ruleId": self.rule_id, "ref": self.ref, "reason": self.reason,
            "owner": self.owner, "expires": self.expires, "status": self.status,
        }
        if self.ticket:
            out["ticket"] = self.ticket
        return out

    def line(self) -> str:
        return "%s ｜ 责任人 %s ｜ 到期 %s%s" % (
            self.reason, self.owner, self.expires,
            " ｜ 单号 %s" % self.ticket if self.ticket else "")


@dataclass
class WaiverBook:
    path: str = ""
    items: list[Waiver] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def active(self) -> list[Waiver]:
        return [w for w in self.items if w.status == ACTIVE]

    def match(self, rule_id: str, ref: str) -> Optional[Waiver]:
        for w in self.active:
            if w.rule_id == rule_id and w.ref == ref:
                return w
        return None

    def __bool__(self) -> bool:
        return bool(self.items or self.rejected)


def _today() -> str:
    return time.strftime("%Y-%m-%d")


def _descriptor_index(descriptors: Iterable[RuleDescriptor]) -> dict[str, RuleDescriptor]:
    return {d.spec.rule_id: d for d in descriptors}


def _validate(item: dict[str, Any], desc: Optional[RuleDescriptor],
              safety_modules: set[str]) -> tuple[Optional[Waiver], str]:
    rule_id = str(item.get("ruleId") or item.get("rule_id") or "").strip()
    ref = str(item.get("ref") or item.get("designator") or "").strip()
    reason = str(item.get("reason") or "").strip()
    owner = str(item.get("owner") or "").strip()
    expires = str(item.get("expires") or "").strip()

    if not rule_id or not ref:
        return None, "规则 ID 与位号必须同时给出（只写规则等于关规则）"
    if not reason or not owner or not expires:
        return None, "缺少理由 / 责任人 / 到期日"
    if desc is None:
        return None, "规则 %s 未注册" % rule_id
    if desc.spec.safety_critical or desc.spec.module in safety_modules:
        return None, "安全关键（%s）不允许豁免" % desc.spec.module
    if desc.spec.severity == "high":
        return None, "高危规则（%s）不允许豁免" % rule_id
    if len(expires) != 10 or expires[4] != "-" or expires[7] != "-":
        return None, "到期日格式应为 YYYY-MM-DD"

    status = ACTIVE if expires >= _today() else EXPIRED
    waiver = Waiver(rule_id=rule_id, ref=ref, reason=reason, owner=owner,
                    expires=expires, ticket=str(item.get("ticket") or "").strip(),
                    status=status)
    return waiver, ""


def load_waivers(path: str = "",
                 descriptors: Optional[Iterable[RuleDescriptor]] = None,
                 safety_modules: Optional[set[str]] = None) -> WaiverBook:
    """读豁免文件。文件不存在视为空（不阻断），格式错误逐条拒绝并留痕。"""
    book = WaiverBook(path=path)
    if not path or not os.path.isfile(path):
        return book
    try:
        import yaml
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    except Exception as exc:  # 解析失败不静默，记一条拒绝理由
        book.rejected.append("豁免文件无法解析：%s" % exc)
        return book

    if not isinstance(data, dict):
        book.rejected.append("豁免文件根节点必须是映射")
        return book

    descs = _descriptor_index(descriptors or [])
    safety = set(safety_modules or {"hv_isolation"})
    raw = data.get("waivers")
    if raw is None:
        return book
    if not isinstance(raw, list):
        book.rejected.append("waivers 必须是列表")
        return book

    for idx, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            book.rejected.append("第 %d 条豁免不是映射" % idx)
            continue
        waiver, why = _validate(item, descs.get(str(item.get("ruleId") or "").strip()),
                                safety)
        if waiver is None:
            book.rejected.append("第 %d 条豁免被拒：%s" % (idx, why))
            continue
        if waiver.status == EXPIRED:
            book.warnings.append("豁免已过期，按未豁免处理：%s %s（到期 %s）"
                                 % (waiver.rule_id, waiver.ref, waiver.expires))
        book.items.append(waiver)
    return book


def apply_waivers(located: list[Any], book: Optional[WaiverBook]) -> int:
    """把命中的豁免挂到结论上（不改等级、不删结论）。返回挂上的条数。"""
    if not book:
        return 0
    hits = 0
    for item in located:
        finding = item.finding
        ref = finding.evidences[0].ref if finding.evidences else ""
        waiver = book.match(finding.rule_id, ref)
        if waiver is None:
            continue
        if getattr(item, "waiver", None) is None:
            item.waiver = waiver
            hits += 1
    return hits
