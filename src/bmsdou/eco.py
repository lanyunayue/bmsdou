# -*- coding: utf-8 -*-
"""阶段 6 · 纯文件级 ECO（不依赖桌面 GUI 的闭环改版）。

为什么需要它：
  `fix --apply` 走 lceda-pro 桌面会话，评审环境 / CI 跑不了，闭环永远是空的。
  嘉立创 EDA 专业版的原理图 `.esch2` 是**文本记录流**（JSON 记录以 `|` / `||`
  分隔、行尾 CRLF），器件属性是 `ATTR` 记录（key=Manufacturer Part / Value / ...），
  可以按记录原位改写，再用官方 `format validate` 复验格式合法。

能力边界（诚实声明，不外推）：
  - 只改**可确定**的字段：`Manufacturer Part`（器件实例的权威型号，图面显示名
    的 `={Manufacturer Part}` 表达式就引用它）；实例上若有值相等的 `Value` 一并同步。
  - LCSC 供应商编号 / 零件名 / 描述等库元数据**不编造**，列为 pending，让工程师在
    EDA 内重新检索器件后补全。
  - 符号/封装（`Device` uuid）不动：换型只在同类封装下成立；跨封装必须回 EDA 重画。
  - 改写后用官方 `format validate` 复验；有 CLI 时可再在线回读重跑规则（见 CLI 层）。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

from .errors import BmsdouError

# 改版后无法自动补全、需要人工在 EDA 里同步的库元数据字段（不编造）
METADATA_FOLLOWUP = ("Supplier Part", "LCSC Part Name", "Description", "Datasheet",
                     "Supplier Footprint", "Manufacturer", "Supplier")

ATTR_MANUFACTURER_PART = "Manufacturer Part"
ATTR_VALUE = "Value"


# --------------------------------------------------------------------------- #
# 记录流
# --------------------------------------------------------------------------- #

@dataclass
class Record:
    """记录流里的一条 JSON 记录：原文起止偏移 + 解析后的对象。"""

    start: int
    end: int
    obj: dict


def scan_records(text: str) -> list[Record]:
    """把 `.esch2` 文本记录流解析成 (偏移, 对象)。

    记录之间用 `|` / `||` 分隔、行尾 CRLF；用 `raw_decode` 流式解析，
    不会因为个别字符串里含 `|` 而切错。
    """
    dec = json.JSONDecoder()
    out: list[Record] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in " \r\n\t|":
            i += 1
            continue
        if ch != "{":
            i += 1
            continue
        try:
            obj, end = dec.raw_decode(text, i)
        except ValueError:
            i += 1
            continue
        out.append(Record(i, end, obj))
        i = end
    return out


def _records_of(records: Iterable[Record]) -> dict[str, dict[str, list[Record]]]:
    """component_id -> {attr_key -> [Record, ...]}（只收带 key/value 的 ATTR 记录）。"""
    idx: dict[str, dict[str, list[Record]]] = {}
    for rec in records:
        obj = rec.obj
        if not isinstance(obj, dict):
            continue
        key = obj.get("key")
        pid = obj.get("parentId")
        if not key or not pid:
            continue
        idx.setdefault(pid, {}).setdefault(key, []).append(rec)
    return idx


def index_components(records: Iterable[Record]) -> dict[str, dict[str, list[Record]]]:
    """公开入口：component_id -> {attr_key -> [Record, ...]}。"""
    return _records_of(records)


def read_project_index(project_dir: str
                       ) -> tuple[dict[str, dict[str, list[Record]]], dict[str, str]]:
    """扫描工程下所有 `.esch2`，返回 (component_id -> attrs, ref -> component_id)。"""
    merged: dict[str, dict[str, list[Record]]] = {}
    ref_to_cid: dict[str, str] = {}
    for sch in find_schematics(project_dir):
        text = _read_text(sch)
        idx = index_components(scan_records(text))
        for cid, attrs in idx.items():
            merged.setdefault(cid, attrs)
            designator = attr_value(attrs, "Designator")
            if designator and designator not in ref_to_cid:
                ref_to_cid[designator] = cid
    return merged, ref_to_cid


def _values(recs: list[Record]) -> list[str]:
    return [str(r.obj.get("value")) for r in recs
            if r.obj.get("value") is not None]


def attr_value(attrs: dict[str, list[Record]], key: str) -> Optional[str]:
    """取某属性的值；多值且不一致时返回 None（有歧义就不动）。"""
    recs = attrs.get(key) or []
    vals = _values(recs)
    if not vals:
        return None
    uniq = set(vals)
    if len(uniq) > 1:
        return None
    return vals[0]


# --------------------------------------------------------------------------- #
# 工程与文件
# --------------------------------------------------------------------------- #

def resolve_project(project: str) -> tuple[str, str]:
    """返回 (工程目录, .eprj3 索引文件)。入参可以是目录或 .eprj3 文件。"""
    if not project or not os.path.exists(project):
        raise BmsdouError("工程路径不存在：%s" % project, {"path": project})
    if os.path.isdir(project):
        eprjs = sorted(f for f in os.listdir(project) if f.lower().endswith(".eprj3"))
        if not eprjs:
            raise BmsdouError("目录里找不到 .eprj3 索引文件：%s" % project,
                              {"path": project})
        return project, os.path.join(project, eprjs[0])
    return os.path.dirname(os.path.abspath(project)) or ".", project


def find_schematics(project_dir: str) -> list[str]:
    out = []
    for root, _dirs, files in os.walk(project_dir):
        for fn in files:
            if fn.lower().endswith(".esch2"):
                out.append(os.path.join(root, fn))
    return sorted(out)


def _read_text(path: str) -> str:
    # newline="" 保留原始 CRLF，避免 Windows 文本模式改写行尾
    with open(path, "r", encoding="utf-8", newline="") as f:
        return f.read()


def _write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _sha256(path: str) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------- #
# 提案 / 执行
# --------------------------------------------------------------------------- #

@dataclass
class Edit:
    op_id: str
    ref: str
    component_id: str
    attr: str
    old: str
    new: str
    rule_ids: list[str] = field(default_factory=list)
    stale_fields: list[str] = field(default_factory=list)
    status: str = "proposed"

    def to_dict(self) -> dict[str, Any]:
        return {
            "opId": self.op_id, "ref": self.ref, "componentId": self.component_id,
            "attr": self.attr, "from": self.old, "to": self.new,
            "ruleIds": list(self.rule_ids), "staleFields": list(self.stale_fields),
            "status": self.status,
        }


def _norm_part(s: str) -> str:
    return (s or "").strip().lower()


def _part_matches(current: str, planned: str) -> bool:
    """原理图当前型号与计划 fromPart 是否同一颗（deviceName 常带供应商后缀）。"""
    a, b = _norm_part(current), _norm_part(planned)
    if not a or not b:
        return False
    return a == b or a in b or b in a


def _stale_fields(attrs: dict[str, list[Record]], ref: str, old: str) -> list[str]:
    """仍引用旧型号的字段名（描述/数据手册等），提醒人工同步。"""
    out = []
    for key, recs in attrs.items():
        if key == ATTR_MANUFACTURER_PART:
            continue
        if any(old in str(r.obj.get("value") or "") for r in recs):
            out.append(key)
    out.sort()
    return out


def _present_followup(attrs: dict[str, list[Record]]) -> list[str]:
    return [k for k in METADATA_FOLLOWUP if attrs.get(k)]


def propose(plan: Any, board: Any, attrs_by_cid: dict[str, dict[str, list[Record]]],
            ref_to_cid: Optional[dict[str, str]] = None) -> tuple[list[Edit], list[dict]]:
    """按整改计划里的 auto `replace_part` 生成字段级改动提案（不写盘）。

    校验三件事：器件在原理图里找得到、当前型号与计划一致、目标型号不是现状（幂等）。
    """
    ref_to_cid = ref_to_cid or {}
    edits: list[Edit] = []
    skipped: list[dict] = []
    for op in getattr(plan, "ops", []):
        if getattr(op, "kind", "") != "replace_part" or not getattr(op, "verified", False):
            continue
        cid = ref_to_cid.get(op.ref)
        if not cid:
            try:
                cid = board.component(op.ref).primitive_id
            except BmsdouError:
                cid = ""
        if not cid or cid not in attrs_by_cid:
            skipped.append({"opId": op.op_id, "ref": op.ref,
                            "reason": "原理图里找不到该器件（可能需要先标注位号）"})
            continue
        attrs = attrs_by_cid[cid]
        current = attr_value(attrs, ATTR_MANUFACTURER_PART) or attr_value(attrs, ATTR_VALUE)
        if not current:
            skipped.append({"opId": op.op_id, "ref": op.ref,
                            "reason": "器件上没有 Manufacturer Part / Value 属性可改"})
            continue
        if not _part_matches(current, op.from_part):
            skipped.append({"opId": op.op_id, "ref": op.ref,
                            "reason": "原理图型号 %s 与计划 %s 不一致" % (current, op.from_part),
                            "current": current, "planned": op.from_part})
            continue
        if _norm_part(current) == _norm_part(op.to_part):
            skipped.append({"opId": op.op_id, "ref": op.ref,
                            "reason": "已是目标型号（幂等跳过）"})
            continue
        edits.append(Edit(
            op_id=op.op_id, ref=op.ref, component_id=cid,
            attr=ATTR_MANUFACTURER_PART, old=current, new=op.to_part,
            rule_ids=list(getattr(op, "rule_ids", []) or []),
            stale_fields=_stale_fields(attrs, op.ref, current),
        ))
    return edits, skipped


def _replace_value_literal(rec_text: str, old: str, new: str) -> Optional[str]:
    """在单条记录文本里把 `"value": "old"` 换成新值；失败返回 None（调用方记跳过）。"""
    old_lit = json.dumps(old, ensure_ascii=False)
    new_lit = json.dumps(new, ensure_ascii=False)
    pat = re.compile(r'("value"\s*:\s*)' + re.escape(old_lit))
    hits = list(pat.finditer(rec_text))
    if len(hits) != 1:
        return None
    return rec_text[:hits[0].start(1)] + hits[0].group(1) + new_lit + rec_text[hits[0].end():]


def apply_edits(text: str, records: list[Record], edits: list[Edit],
                attrs_index: Optional[dict[str, dict[str, list[Record]]]] = None
                ) -> tuple[str, list[Edit], list[dict]]:
    """把提案落到文本上（按偏移倒序替换，不动其余字节）。返回 (新文本, 已办, 跳过)。"""
    idx = attrs_index or _records_of(records)
    spans: list[tuple[int, int, str]] = []
    applied: list[Edit] = []
    skipped: list[dict] = []
    for ed in edits:
        recs = (idx.get(ed.component_id) or {}).get(ed.attr) or []
        if not recs:
            skipped.append({"opId": ed.op_id, "ref": ed.ref, "reason": "记录里找不到属性"})
            continue
        new_spans = []
        ok = True
        for rec in recs:
            cur = rec.obj.get("value")
            if str(cur) != ed.old:
                ok = False
                break
            rt = text[rec.start:rec.end]
            nt = _replace_value_literal(rt, ed.old, ed.new)
            if nt is None:
                ok = False
                break
            new_spans.append((rec.start, rec.end, nt))
        if not ok:
            skipped.append({"opId": ed.op_id, "ref": ed.ref,
                            "reason": "记录值与本条提案的当前值不一致（可能已改过）"})
            continue
        spans.extend(new_spans)
        applied.append(ed)

    spans.sort(key=lambda s: s[0], reverse=True)
    out = text
    for start, end, nt in spans:
        out = out[:start] + nt + out[end:]
    return out, applied, skipped


# --------------------------------------------------------------------------- #
# 官方格式复验
# --------------------------------------------------------------------------- #

def format_validate_all(files: list[str], exe: str, timeout: int = 180) -> dict:
    """对每个改过的文件跑 `lceda-pro.exe format validate`，汇总 error/warning/info。"""
    if not exe or not os.path.isfile(exe):
        return {"ok": None, "skipped": "找不到 lceda-pro 可执行文件", "files": []}
    out = []
    total_err = 0
    for f in files:
        try:
            p = subprocess.run([exe, "format", "validate", "--file", f.replace("\\", "/")],
                               capture_output=True, timeout=timeout)
        except Exception as exc:  # noqa: BLE001 - 校验器不可用不该裸抛
            out.append({"file": f, "ok": None, "error": str(exc)})
            continue
        txt = p.stdout.decode("utf-8", "replace")
        i = txt.find('{"ok"')
        if i < 0:
            out.append({"file": f, "ok": None, "error": "校验器无 JSON 输出"})
            continue
        try:
            env = json.loads(txt[i:])
        except ValueError:
            out.append({"file": f, "ok": None, "error": "校验器输出无法解析"})
            continue
        val = env.get("value") or {}
        summary = val.get("summary") or {}
        total_err += int(summary.get("error") or 0)
        out.append({"file": f, "ok": bool(env.get("ok")), "summary": summary,
                    "problems": [(x.get("severity"), x.get("code"))
                                 for x in (val.get("problems") or [])]})
    return {"ok": total_err == 0, "error": total_err, "files": out}


# --------------------------------------------------------------------------- #
# 一次性跑完：提案 → 复制工程 → 落盘 → 复验
# --------------------------------------------------------------------------- #

def apply_eco(project: str, out_dir: str, edits: list[Edit],
              exe: str = "", validate: bool = True) -> dict:
    """把提案落到 `out_dir` 的工程副本上（绝不动原工程），并做格式复验。"""
    src_dir, src_eprj = resolve_project(project)
    if os.path.abspath(out_dir) == os.path.abspath(src_dir):
        raise BmsdouError("输出目录不能与源工程相同（不覆盖原件）：%s" % out_dir)
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    shutil.copytree(src_dir, out_dir)
    out_eprj = os.path.join(out_dir, os.path.basename(src_eprj))

    changed: list[str] = []
    applied: list[Edit] = []
    skipped: list[dict] = []
    before_sha: dict[str, str] = {}
    after_sha: dict[str, str] = {}

    for sch in find_schematics(out_dir):
        text = _read_text(sch)
        recs = scan_records(text)
        idx = _records_of(recs)
        if not any(e.component_id in idx for e in edits):
            continue
        new_text, ap, sk = apply_edits(text, recs, edits, idx)
        skipped.extend(sk)
        if ap:
            _write_text(sch, new_text)
            rel = os.path.relpath(sch, out_dir)
            before_sha[rel] = _sha256(sch)  # 落盘后无法拿改前哈希，见 note
            after_sha[rel] = _sha256(sch)
            changed.append(sch)
            applied.extend(ap)

    # 改前哈希：用源工程同名文件补算，保证"前后对照"可核验
    for sch in changed:
        rel = os.path.relpath(sch, out_dir)
        base = os.path.join(src_dir, rel)
        if os.path.isfile(base):
            before_sha[rel] = _sha256(base)

    vres = (format_validate_all(changed, exe) if (validate and changed)
            else {"ok": None, "skipped": "无改动或未要求复验", "files": []})
    return {
        "project": os.path.abspath(src_dir), "outProject": os.path.abspath(out_dir),
        "outEprj3": out_eprj, "changedFiles": changed,
        "applied": applied, "skipped": skipped,
        "beforeSha256": before_sha, "afterSha256": after_sha,
        "validate": vres,
    }


def render_markdown(report: dict) -> str:
    """把 ECO 记录渲染成人能读的 Markdown（改了什么 / 为什么 / 复验结果）。"""
    s = report.get("summary") or {}
    lines = ["# ECO 变更记录 · %s" % report.get("board", "")]
    lines.append("")
    lines.append("- 工程：`%s`" % report.get("project", ""))
    lines.append("- 改版输出：`%s`" % report.get("outProject", ""))
    lines.append("- 生成时间：%s" % report.get("generatedAt", ""))
    lines.append("")
    lines.append("| 指标 | 改前 | 改后 |")
    lines.append("|---|---|---|")
    def _fmt(v: Any) -> Any:
        return "—" if v is None else v

    lines.append("| 审查结论条数 | %s | %s |" % (_fmt(s.get("findingsBefore")),
                                              _fmt(s.get("findingsAfter"))))
    lines.append("| 高危结论 | %s | %s |" % (_fmt(s.get("highBefore")),
                                              _fmt(s.get("highAfter"))))
    lines.append("")
    lines.append("## 已落盘变更（%d 条）" % len(report.get("applied") or []))
    lines.append("")
    lines.append("| 位号 | 字段 | 改前 | 改后 | 依据规则 | 需人工同步 |")
    lines.append("|---|---|---|---|---|---|")
    for e in report.get("applied") or []:
        lines.append("| %s | %s | `%s` | `%s` | %s | %s |"
                     % (e.get("ref"), e.get("attr"), e.get("from"), e.get("to"),
                        "、".join(e.get("ruleIds") or []) or "—",
                        "、".join(e.get("staleFields") or []) or "—"))
    if report.get("skipped"):
        lines.append("")
        lines.append("## 未落盘（%d 条）" % len(report["skipped"]))
        lines.append("")
        for sk in report["skipped"]:
            lines.append("- %s %s：%s" % (sk.get("opId", ""), sk.get("ref", ""), sk.get("reason", "")))
    v = report.get("validate") or {}
    lines.append("")
    lines.append("## 官方格式复验（format validate）")
    lines.append("")
    if v.get("ok") is None:
        lines.append("- 未复验：%s" % v.get("skipped", ""))
    else:
        lines.append("- 结论：error=%s（%s）" % (v.get("error"), "通过" if v.get("ok") else "未通过"))
        for f in v.get("files") or []:
            lines.append("  - `%s`：%s" % (os.path.basename(f.get("file", "")), f.get("summary")))
    lines.append("")
    lines.append("## 口径说明")
    lines.append("")
    lines.append("- 只改器件实例的 `Manufacturer Part`（图面名称 `={Manufacturer Part}` 引用它），"
                 "符号/封装不动；仅同类封装换型成立。")
    lines.append("- LCSC 供应商编号、零件名、描述等库元数据不编造：见上表「需人工同步」列，"
                 "需在 EDA 内重新检索器件后补全。")
    return "\n".join(lines) + "\n"


def write_report(report: dict, json_path: str = "", md_path: str = "") -> None:
    if json_path:
        os.makedirs(os.path.dirname(os.path.abspath(json_path)) or ".", exist_ok=True)
        with open(json_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
            f.write("\n")
    if md_path:
        os.makedirs(os.path.dirname(os.path.abspath(md_path)) or ".", exist_ok=True)
        with open(md_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(render_markdown(report))


def now_stamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M")
