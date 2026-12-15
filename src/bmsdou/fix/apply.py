# -*- coding: utf-8 -*-
"""阶段 4 · 整改回写（走真实 CLI）。

三段式，绝不一把梭：
  1. **预览**：把变更计划渲染成人能读的差异清单，不碰工程文件；
  2. **执行**：只在 `--apply` 时打开 CLI 会话，逐条 `sch_SourcePrimitiveComponent.replace`
     换型号，每条替换后立刻 `get` 回读型号，对不上就算失败；
  3. **复查**：回写完成后重新在线回读整板并复跑规则，给出「改前 / 改后」对照，
     不靠「CLI 返回 ok」就当整改完成。

只做换型号这一类可验证操作；结构变更（加器件、改连接）不在自动回写范围，计划里
标 manual，避免自动改图把工程改坏。
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Optional

from ..cli.client import DEFAULT_EXE, EdaClient
from ..errors import BmsdouError
from ..parser.schematic import read_board_online
from .plan import FixPlan, ChangeOp

JS_PROBE = """
const out = {ok: true};
try {
  for (let i = 0; i < 3; i++) {
    try { await eda.dmt_Project.waitForReady(undefined, 3000); } catch (e) {}
    const pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
    if (pages && pages.length) { out.pages = pages; break; }
  }
  const info = await eda.dmt_Project.getCurrentProjectInfo();
  out.projectId = info && (info.uuid || info.projectUuid || info.id || info.projectId);
  const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
  const nameOf = {};
  for (const s of (schs || [])) { nameOf[s.uuid] = s.name; }
  out.pages = (out.pages || []).map(function (p) {
    const tb = p.titleBlockData || {};
    return {
      page: p.name, pageUuid: p.uuid,
      schematic: nameOf[p.parentSchematicUuid] || '',
      width: parseFloat(((tb.Width || {}).value) || 1170),
      height: parseFloat(((tb.Height || {}).value) || 825)
    };
  });
  if (!out.projectId) { out.ok = false; out.error = '拿不到 projectId（工程未就绪）'; }
  if (!out.pages.length) { out.ok = false; out.error = '工程内没有图页（工程未就绪）'; }
} catch (e) { out.ok = false; out.error = String(e && e.message || e); }
return out;
"""


def probe_project(client: Any, session: str, timeout: int = 180,
                  attempts: int = 6) -> dict[str, Any]:
    """工程刚打开时 API 未就绪，按既有真机口径重试若干次再判定失败。"""
    last: dict[str, Any] = {}
    for _ in range(attempts):
        last = client.invoke_js(session, JS_PROBE, timeout=timeout) or {}
        if last.get("ok") and last.get("pages"):
            return last
        time.sleep(1.0)
    return last

JS_REPLACE = """
const A = __CLI__.args;
const ID = {projectId: A.projectId, schematicName: A.schematic, pageName: A.page};
const out = {ok: true, results: []};
function realName(props, c, detail) {
  const cand = [props["Manufacturer Part"], props["Supplier Part"],
                props.DeviceName, props["Device Name"], c.name, detail.name];
  for (const v of cand) {
    const s = (v === null || v === undefined) ? "" : String(v).trim();
    if (s && s.charAt(0) !== "=") { return s; }
  }
  return "";
}
async function nameOfDesignator(ref) {
  const comps = await eda.sch_PrimitiveComponent.getAll('part');
  for (const c of comps) {
    const pid = c.getState_PrimitiveId();
    const g = await eda.sch_SourcePrimitiveComponent.get(
      Object.assign({}, ID, {primitiveId: pid}));
    const detail = (g && g.value) || {};
    const props = detail.properties || {};
    const des = props.Designator || c.designator || '';
    if (des === ref) { return realName(props, c, detail); }
  }
  return '';
}
for (const op of A.ops) {
  const res = {opId: op.opId, ref: op.ref, target: op.toPart, ok: false, attempts: []};
  try {
    res.before = await nameOfDesignator(op.ref);
    const tries = [op.toPart].concat(op.alternatives || []);
    for (const cand of tries) {
      const hits = await eda.lib_Device.search(cand);
      const list = Array.isArray(hits) ? hits : ((hits && hits.list) || []);
      const d = list.filter(function (x) { return x && x.name === cand; })[0];
      if (!d) { res.attempts.push(cand + ': 库中找不到'); continue; }
      const r = await eda.sch_SourcePrimitiveComponent.replace(Object.assign({}, ID, {
        primitiveId: op.primitiveId, libraryUuid: d.libraryUuid, name: d.name
      }));
      if (!r || r.ok === false) {
        const err = (r && r.error) || {};
        res.attempts.push(cand + ': ' + (err.code || 'FAIL') + ' ' + (err.message || ''));
        if (err.code === 'REPLACE_REJECTED') { res.rejected = true; }
        res.error = 'replace 失败: ' + JSON.stringify(err || r);
        continue;
      }
      res.target = cand;
      res.after = await nameOfDesignator(op.ref);
      res.ok = (res.after === cand);
      if (!res.ok) {
        res.error = '回读型号不一致: ' + (res.after || '(空)');
        res.attempts.push(cand + ': 回读 ' + (res.after || '(空)'));
        continue;
      }
      res.error = '';
      break;
    }
    if (!res.ok && res.rejected && res.error === '') { res.rejected = true; }
  } catch (e) {
    res.error = String(e && e.message || e);
  }
  out.results.push(res);
}
return out;
"""


@dataclass
class ApplyEntry:
    op_id: str
    ref: str
    target: str
    ok: bool
    before: str = ""
    after: str = ""
    error: str = ""
    rejected: bool = False
    attempts: list[str] = field(default_factory=list)
    note: str = ""            # 例如 "already_target"（幂等跳过）

    def to_dict(self) -> dict[str, Any]:
        out = {"opId": self.op_id, "ref": self.ref, "target": self.target,
               "ok": self.ok, "before": self.before, "after": self.after}
        if self.rejected:
            out["rejectedBy"] = "eda_symbol_geometry"
        if self.attempts:
            out["attempts"] = list(self.attempts)
        if self.error:
            out["error"] = self.error
        if self.note:
            out["note"] = self.note
        return out


@dataclass
class ApplyReport:
    project: str
    board: str = ""
    entries: list[ApplyEntry] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    before: dict[str, Any] = field(default_factory=dict)
    after: dict[str, Any] = field(default_factory=dict)
    started: str = ""
    finished: str = ""

    @property
    def ok_count(self) -> int:
        return sum(1 for e in self.entries if e.ok)

    @property
    def failed_count(self) -> int:
        return sum(1 for e in self.entries if not e.ok)

    def to_dict(self) -> dict[str, Any]:
        from ..report.provenance import build_provenance, public_path

        prov = build_provenance(self.project)
        return {
            # 交付件不外带构建机绝对路径：工程路径脱敏，附输入指纹供核对是同一份工程
            "project": public_path(self.project), "board": self.board,
            "projectSha256": prov["inputSha256"],
            "started": self.started, "finished": self.finished,
            "applied": self.ok_count, "failed": self.failed_count,
            "entries": [e.to_dict() for e in self.entries],
            "errors": list(self.errors),
            "before": self.before, "after": self.after,
        }


def preview(plan: FixPlan) -> str:
    """人读差异清单：只列可自动回写的条目，manual 单独提示。"""
    lines = ["# 整改预览 · %s" % plan.board, ""]
    auto = [o for o in plan.ops if o.kind == "replace_part" and o.verified]
    lines.append("将自动回写 %d 条（均已干跑验证），其余 %d 条需人工整改。"
                 % (len(auto), len(plan.ops) - len(auto)))
    lines.append("")
    for op in auto:
        lines.append("- [%s] %s：`%s` → `%s`" % (op.op_id, op.ref, op.from_part,
                                                 op.to_part))
        lines.append("    %s" % op.note)
    if not auto:
        lines.append("无可自动回写项。")
    return "\n".join(lines) + "\n"


def _summary(result: Any) -> dict[str, Any]:
    s = result.summary()
    return {"total": s["total"], "high": s["high"], "medium": s["medium"],
            "low": s["low"], "clusters": s["clusters"]}


def classify_ops(plan: FixPlan, board: Any) -> tuple[list[dict[str, Any]], list[ApplyEntry]]:
    """幂等分类：把可自动回写项拆成「真正要改」与「已是目标型号，跳过」。

    连续 apply 两次时，第二次的板模型里目标位号已经是 to_part；若照旧下发
    replace，等于对工程做无意义的重复写。这里提前识别并记成一条 ok 的
    no-op（before==after==target），保证第二次回写零变更、日志可核对。

    返回 (待下发 ops, 幂等跳过的 ApplyEntry 列表)。
    """
    ops: list[dict[str, Any]] = []
    noops: list[ApplyEntry] = []
    for op in plan.ops:
        if op.kind != "replace_part" or not op.verified:
            continue
        try:
            comp = board.component(op.ref)
        except BmsdouError:
            # 找不到位号交给主流程记录失败，避免在此吞掉上下文。
            ops.append({"opId": op.op_id, "ref": op.ref, "toPart": op.to_part,
                        "alternatives": list(op.alternatives), "primitiveId": ""})
            continue
        if comp.device_name == op.to_part:
            noops.append(ApplyEntry(op.op_id, op.ref, op.to_part, True,
                                    before=comp.device_name,
                                    after=comp.device_name,
                                    note="already_target"))
            continue
        ops.append({"opId": op.op_id, "ref": op.ref, "toPart": op.to_part,
                    "alternatives": list(op.alternatives),
                    "primitiveId": comp.primitive_id})
    return ops, noops


def apply_plan(plan: FixPlan, project_path: str, exe: Optional[str] = None,
               config: Optional[Any] = None, timeout: int = 180) -> ApplyReport:
    """在真实工程上执行换型号回写，并做回读 + 复查。"""
    from ..agent.review import build_review

    report = ApplyReport(project=project_path, board=plan.board)
    report.started = time.strftime("%Y-%m-%d %H:%M:%S")
    auto = [o for o in plan.ops if o.kind == "replace_part" and o.verified]
    if not auto:
        report.errors.append("计划里没有通过干跑验证的可自动回写项，未打开工程")
        report.finished = time.strftime("%Y-%m-%d %H:%M:%S")
        return report

    client = EdaClient(exe or DEFAULT_EXE, timeout=timeout)
    try:
        session = client.open(project_path)
    except BmsdouError as exc:
        report.errors.append("打开工程失败：%s" % exc)
        report.finished = time.strftime("%Y-%m-%d %H:%M:%S")
        return report

    try:
        probe = probe_project(client, session, timeout=timeout)
        if not probe or probe.get("ok") is False:
            report.errors.append("工程探测失败：%s" % (probe or {}).get("error"))
            return report
        pages = probe.get("pages") or []
        page = pages[0]
        project_id = probe.get("projectId")

        board = read_board_online(
            client, session, project_id=project_id, schematic=page["schematic"],
            page=page["page"], page_uuid=page["pageUuid"],
            page_w=page["width"], page_h=page["height"],
            board_name=os.path.basename(project_path))
        report.board = board.name
        report.before = _summary(build_review(board, config=config))

        ops, noops = classify_ops(plan, board)
        report.entries.extend(noops)
        if not ops:
            # 所有自动项都已是目标型号 → 幂等命中，本次零变更，不开回写调用。
            report.after = dict(report.before)
            return report

        resp = client.invoke_js(session, JS_REPLACE, args={
            "projectId": project_id, "schematic": page["schematic"],
            "page": page["page"], "ops": ops}, timeout=max(timeout, 300))
        if not resp or resp.get("ok") is False:
            report.errors.append("回写调用失败：%s" % (resp or {}).get("error"))
            return report
        for item in resp.get("results") or []:
            report.entries.append(ApplyEntry(
                op_id=item.get("opId", ""), ref=item.get("ref", ""),
                target=item.get("target", ""), ok=bool(item.get("ok")),
                before=item.get("before", ""), after=item.get("after", ""),
                error=item.get("error", ""), rejected=bool(item.get("rejected")),
                attempts=[str(a) for a in (item.get("attempts") or [])]))

        # 复查：重新回读 + 复跑，不看 CLI 的 ok 说话
        board2 = read_board_online(
            client, session, project_id=project_id, schematic=page["schematic"],
            page=page["page"], page_uuid=page["pageUuid"],
            page_w=page["width"], page_h=page["height"],
            board_name=board.name)
        report.after = _summary(build_review(board2, config=config))
    except BmsdouError as exc:
        report.errors.append("回写过程异常：%s" % exc)
    finally:
        try:
            client.session_close(session)
        except BmsdouError:
            pass
        report.finished = time.strftime("%Y-%m-%d %H:%M:%S")
    return report


def write_apply_log(report: ApplyReport, path: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(report.to_dict(), f, ensure_ascii=False, indent=2)
        f.write("\n")
    return path


def render_apply_markdown(report: ApplyReport) -> str:
    from ..report.provenance import public_path

    lines = ["# 回写执行记录", ""]
    lines.append("- 工程：`%s`" % public_path(report.project))
    lines.append("- 板名：%s" % (report.board or "-"))
    lines.append("- 起止：%s → %s" % (report.started, report.finished))
    lines.append("- 结果：成功 %d 条，失败 %d 条" % (report.ok_count,
                                                  report.failed_count))
    if report.before and report.after:
        b, a = report.before, report.after
        lines.append("- 复查：结论 %d → %d 条（高 %d → %d，簇 %d → %d）"
                     % (b["total"], a["total"], b["high"], a["high"],
                        b["clusters"], a["clusters"]))
    lines.append("")
    lines.append("| 编号 | 位号 | 目标型号 | 结果 | 回读 |")
    lines.append("|---|---|---|---|---|")
    for e in report.entries:
        if e.ok:
            status, detail = "成功", e.after or "-"
        elif e.rejected:
            status = "失败（符号不兼容，转人工）"
            detail = (e.error or "").replace("|", "/")
        else:
            status, detail = "失败", (e.after or e.error or "-").replace("|", "/")
        lines.append("| %s | %s | %s | %s | %s |"
                     % (e.op_id, e.ref, e.target, status, detail))
    fails = [e for e in report.entries if e.attempts and not e.ok]
    if fails:
        lines.append("")
        lines.append("## 候选尝试明细（EDA 符号几何校验）")
        for e in fails:
            lines.append("- %s %s：" % (e.op_id, e.ref))
            for a in e.attempts:
                lines.append("  - %s" % a.replace("|", "/"))
    if report.errors:
        lines.append("")
        lines.append("## 异常")
        for err in report.errors:
            lines.append("- %s" % err)
    return "\n".join(lines) + "\n"
