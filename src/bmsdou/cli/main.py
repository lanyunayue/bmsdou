# -*- coding: utf-8 -*-
"""阶段 4 · 命令行入口。

    python -m bmsdou review <board> --out reports/        # 出一份审查报告（含调度日志）
    python -m bmsdou fix <board> --plan-out plan.json     # 生成整改计划（含干跑验证）
    python -m bmsdou fix <board> --apply <工程.eprj3>     # 走 CLI 回写 + 回读复查
    python -m bmsdou eco <board> --project <工程> --out <目录> --apply
                                                          # 纯文件级 ECO（不依赖桌面 GUI）
    python -m bmsdou doctor                               # CLI 版本握手

`<board>` 可以是 ground-truth manifest，也可以是 `.eprj3` 工程（自动走 CLI 在线回读）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any, Optional

from .. import __version__
from ..agent.review import ReviewResult, build_review
from ..errors import BmsdouError, ProjectNotFound
from ..fix.apply import apply_plan, preview, render_apply_markdown, write_apply_log
from ..fix.plan import FixPlan, build_plan
from ..report.markdown import write_reports
from ..report.provenance import build_provenance
from ..report.sarif import write_sarif
from ..rules.config import RuleConfig
from ..rules.modules import all_descriptors
from ..rules.waiver import load_waivers

DEFAULT_CONFIG = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                              "rules", "config.yaml")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
DEFAULT_WAIVERS = os.path.join(ROOT, "waivers.yaml")


def _load(path: str, client_cfg: Optional[dict[str, Any]] = None) -> Any:
    """按扩展名选解析路径：manifest 走离线，.eprj3 走 CLI 在线回读。

    入口先做存在性校验：文件缺失必须在碰 CLI 之前就归类为 ProjectNotFound，
    否则 CLI 打开一个不存在的路径只会得到"工程未就绪"，被误判成工程损坏。
    """
    if not path or not os.path.isfile(path):
        raise ProjectNotFound("输入文件不存在或不是文件：%s" % path, {"path": path})
    if path.lower().endswith(".manifest.json") or path.lower().endswith(".json"):
        from ..parser.manifest import parse_manifest
        return parse_manifest(path)
    if path.lower().endswith(".eprj3"):
        return _load_online(path, client_cfg or {})
    raise BmsdouError("无法识别的输入：%s（支持 ground-truth manifest 或 .eprj3）"
                      % path, {"path": path})


def _load_online(path: str, cfg: dict[str, Any]) -> Any:
    from ..cli.client import DEFAULT_EXE, EdaClient
    from ..fix.apply import probe_project
    from ..parser.schematic import read_board_online

    client = EdaClient(cfg.get("exe") or DEFAULT_EXE, timeout=int(cfg.get("timeout", 180)))
    session = client.open(path)
    try:
        probe = probe_project(client, session, timeout=int(cfg.get("timeout", 180)))
        if not probe or probe.get("ok") is False:
            raise BmsdouError("工程探测失败：%s" % (probe or {}).get("error"))
        page = (probe.get("pages") or [])[0]
        return read_board_online(
            client, session, project_id=probe["projectId"],
            schematic=page["schematic"], page=page["page"],
            page_uuid=page["pageUuid"], page_w=page["width"],
            page_h=page["height"], board_name=os.path.basename(path))
    finally:
        try:
            client.session_close(session)
        except BmsdouError:
            pass


def _llm_explain(result: Any, args: argparse.Namespace) -> dict[str, Any]:
    """模型机理解释（默认路径）：检测到 Key 就调，调崩显式降级，绝不改结论。"""
    from ..agent import llm as llm_mod

    if getattr(args, "no_llm", False):
        return {"status": "disabled", "reason": "--no-llm"}
    findings = [item.finding.to_dict() for item in result.located]
    if not findings:
        return {"status": "skipped", "reason": "本板无结论可解释"}
    preferred = getattr(args, "llm_provider", "") or ""
    provider = llm_mod.pick_provider(preferred)
    if not provider:
        return {"status": "skipped",
                "reason": "未检测到任何厂商 API Key（%s）"
                          % " / ".join(llm_mod.missing_env_names()),
                "findings": len(findings)}
    t0 = time.time()
    res = llm_mod.explain_findings(provider, findings,
                                   model=getattr(args, "llm_model", "") or "")
    out: dict[str, Any] = {
        "provider": res.provider, "model": res.model,
        "status": "ok" if res.ok else "failed",
        "reason": res.error, "findings": len(findings),
        "chars": len(res.text or ""),
        "elapsedMs": int((time.time() - t0) * 1000),
        "usage": res.usage,
    }
    if res.ok:
        out["text"] = res.text
    return out


def cmd_review(args: argparse.Namespace) -> int:
    config = RuleConfig.load(args.config or DEFAULT_CONFIG)
    board = _load(args.board, {"exe": args.exe, "timeout": args.timeout})
    command = "python -m bmsdou review %s --rule {rule}" % args.board
    waiver_path = "" if args.no_waivers else (args.waivers or DEFAULT_WAIVERS)
    book = load_waivers(waiver_path, all_descriptors())
    result = build_review(board, config=config, command=command, waivers=book)

    # 单规则回放：只打印指定规则的结论，不覆盖整板报告。
    if args.rule:
        wanted = set(args.rule)
        items = [i for i in result.located if i.finding.rule_id in wanted]
        unknown = wanted - {i.finding.rule_id for i in result.located}
        print("规则回放：%s" % "、".join(sorted(wanted)))
        print("命中 %d 条" % len(items))
        for item in items:
            f, loc = item.finding, item.location
            print("  [%s] %s" % (f.severity, f.title))
            print("    位置 %s 区（%s）%s.%s 网络 %s"
                  % (loc.zone, loc.zoneLabel, loc.ref, loc.pin, loc.net or "-"))
            print("    判定 %s" % f.message)
            for ev in f.evidences:
                if ev.command:
                    print("    复现 %s" % ev.command)
                    break
        if unknown and not items:
            print("（该规则在本板上未命中，可能被调度跳过或本板无此类风险）")
        return 0 if items else 2

    outdir = args.out or os.path.join("reports", result.profile.name)
    command = "python -m bmsdou review %s --out %s" % (args.board, outdir)
    meta = {
        "source": "CLI 在线回读" if args.board.lower().endswith(".eprj3")
        else "ground-truth manifest（离线结构化数据）",
        "generated_at": time.strftime("%Y-%m-%d %H:%M"),
        "version": "bmsdou %s" % __version__,
        "command": command,
        "provenance": build_provenance(args.board, command),
    }
    meta["llm"] = _llm_explain(result, args)
    paths = write_reports(result, outdir, meta=meta)
    lm = meta["llm"]
    if lm.get("status") == "ok":
        print("模型解释：%s / %s ｜ 成功（%d 条结论，%d 字，%d ms）"
              % (lm.get("provider"), lm.get("model"), lm.get("findings", 0),
                 lm.get("chars", 0), lm.get("elapsedMs", 0)))
    elif lm.get("status") == "skipped":
        print("模型解释：跳过（%s）" % lm.get("reason"))
    elif lm.get("status") == "failed":
        print("模型解释：%s / %s ｜ 失败（%s），已降级为规则结论"
              % (lm.get("provider"), lm.get("model"), lm.get("reason")))
    if args.sarif:
        sarif_path = write_sarif(result, args.sarif, meta=meta)
        paths["sarif"] = sarif_path
    s = result.summary()
    print("板 %s：结论 %d 条（高 %d / 中 %d / 低 %d），风险簇 %d 个；规则 %d 跑 / %d 跳"
          % (s["board"], s["total"], s["high"], s["medium"], s["low"],
             s["clusters"], s["rulesRun"], s["rulesSkipped"]))
    print("规则集指纹 sha256:%s ｜ 输入指纹 sha256:%s"
          % (meta["provenance"]["rulesetSha256"][:16],
             (meta["provenance"]["inputSha256"] or "n/a")[:16]))
    if s.get("waived"):
        print("工程豁免 %d 条（已标注，仍计入统计）" % s["waived"])
    print("报告：%s" % paths["markdown"])
    print("机读：%s" % paths["json"])
    if paths.get("sarif"):
        print("SARIF：%s" % paths["sarif"])
    if s["rejectedOverrides"]:
        print("配置越权已拦截：%s" % "；".join(s["rejectedOverrides"]))
    for msg in result.waiverRejected:
        print("豁免被拒：%s" % msg)
    for msg in result.waiverWarnings:
        print("豁免提示：%s" % msg)
    return 0 if s["total"] == 0 or s["high"] == 0 else 2


def cmd_fix(args: argparse.Namespace) -> int:
    config = RuleConfig.load(args.config or DEFAULT_CONFIG)
    board = _load(args.board, {"exe": args.exe, "timeout": args.timeout})
    result = build_review(board, config=config,
                          command="python -m bmsdou fix %s" % args.board)
    plan = build_plan(result, board, config=config)
    if args.plan_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.plan_out)) or ".", exist_ok=True)
        with open(args.plan_out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(plan.to_dict(), f, ensure_ascii=False, indent=2)
            f.write("\n")
        print("整改计划：%s" % args.plan_out)
    print(preview(plan))
    if args.plan_md:
        with open(args.plan_md, "w", encoding="utf-8", newline="\n") as f:
            f.write(plan.to_markdown())
        print("整改清单：%s" % args.plan_md)
    if not args.apply:
        return 0

    report = apply_plan(plan, args.apply, exe=args.exe, config=config,
                        timeout=args.timeout)
    log_path = args.log or os.path.join("reports", "apply-log.json")
    write_apply_log(report, log_path)
    print(render_apply_markdown(report))
    print("执行日志：%s" % log_path)
    return 0 if report.failed_count == 0 and not report.errors else 3


def cmd_eco(args: argparse.Namespace) -> int:
    """纯文件级 ECO 闭环：提案 → 副本落盘 → 官方格式复验 →（可选）在线回读重跑规则。"""
    from .. import eco as eco_mod

    config = RuleConfig.load(args.config or DEFAULT_CONFIG)
    board = _load(args.board, {"exe": args.exe, "timeout": args.timeout})
    command = "python -m bmsdou eco %s --project %s" % (args.board, args.project)
    result = build_review(board, config=config, command=command)
    plan = build_plan(result, board, config=config)

    proj_dir, _eprj = eco_mod.resolve_project(args.project)
    if os.path.abspath(args.out) == os.path.abspath(proj_dir):
        raise BmsdouError("--out 不能等于源工程目录（不覆盖原件）", {"out": args.out})
    attrs, ref_to_cid = eco_mod.read_project_index(proj_dir)
    edits, skipped = eco_mod.propose(plan, board, attrs, ref_to_cid)

    print("ECO 提案：%d 条可落盘 / %d 条跳过（整改计划 %d 条操作，其中自动 %d 条）"
          % (len(edits), len(skipped), len(plan.ops), plan.auto_count))
    for e in edits:
        print("  [%s] %s  %s：%s → %s（规则 %s）"
              % (e.op_id, e.ref, e.attr, e.old, e.new, "、".join(e.rule_ids) or "-"))
        if e.stale_fields:
            print("       需人工同步：%s" % "、".join(e.stale_fields))
    for sk in skipped:
        print("  跳过 %s %s：%s" % (sk.get("opId", ""), sk.get("ref", ""),
                                 sk.get("reason", "")))

    if not args.apply:
        print("（预览模式：加 --apply 才写改版工程副本）")
        return 0

    from ..cli.client import DEFAULT_EXE
    res = eco_mod.apply_eco(args.project, args.out, edits,
                            exe=args.exe or DEFAULT_EXE, validate=True)
    before = result.summary()
    report: dict[str, Any] = {
        "board": getattr(board, "name", args.board),
        "project": res["project"], "outProject": res["outProject"],
        "outEprj3": res["outEprj3"], "generatedAt": eco_mod.now_stamp(),
        "applied": [e.to_dict() for e in res["applied"]],
        "skipped": skipped + res["skipped"],
        "changedFiles": res["changedFiles"],
        "beforeSha256": res["beforeSha256"], "afterSha256": res["afterSha256"],
        "validate": res["validate"],
        "summary": {
            "findingsBefore": before["total"], "highBefore": before["high"],
            "findingsAfter": None, "highAfter": None,
            "cleared": None,
        },
    }
    for e in report["applied"]:
        e["status"] = "applied"

    v = res["validate"]
    if v.get("ok") is None:
        print("格式复验：未执行（%s）" % v.get("skipped", ""))
    else:
        print("格式复验：error=%s（%s）" % (v.get("error"), "通过" if v.get("ok") else "未通过"))

    if args.verify_online:
        try:
            after_board = _load_online(res["outEprj3"],
                                       {"exe": args.exe, "timeout": args.timeout})
            after = build_review(after_board, config=config,
                                 command=command + " --verify-online")
            a = after.summary()
            report["summary"]["findingsAfter"] = a["total"]
            report["summary"]["highAfter"] = a["high"]
            report["summary"]["cleared"] = before["total"] - a["total"]
            report["verification"] = {"online": True, "after": a}
            print("在线复验：改前 %d 条（高 %d）→ 改后 %d 条（高 %d），清零 %d 条"
                  % (before["total"], before["high"], a["total"], a["high"],
                     before["total"] - a["total"]))
        except BmsdouError as exc:
            report["verification"] = {"online": False, "error": str(exc)}
            print("在线复验跳过：%s" % exc)

    json_path = args.report_json or os.path.join(args.out, "eco-record.json")
    md_path = args.report_md or os.path.join(args.out, "eco-record.md")
    eco_mod.write_report(report, json_path, md_path)
    print("ECO 记录：%s" % json_path)
    print("ECO 记录：%s" % md_path)
    if v.get("ok") is False:
        return 3
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from ..cli.client import DEFAULT_EXE, EdaClient
    client = EdaClient(args.exe or DEFAULT_EXE, timeout=60)
    try:
        cap = client.handshake()
    except BmsdouError as exc:
        print("握手失败：%s" % exc)
        return 1
    print("connected=%s versionMatch=%s bridge=%s mode=%s"
          % (cap.connected, cap.version_match, cap.bridge_version, cap.mode))
    for note in cap.notes:
        print("note: %s" % note)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bmsdou",
                                description="BMS 继电器采集板设计风险前置筛查")
    p.add_argument("--version", action="version", version="bmsdou %s" % __version__)
    p.add_argument("--exe", default="", help="lceda-pro 可执行文件路径")
    p.add_argument("--timeout", type=int, default=180)
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("review", help="审查一块板并出报告")
    r.add_argument("board", help="ground-truth manifest 或 .eprj3")
    r.add_argument("--out", default="", help="报告输出目录")
    r.add_argument("--sarif", default="", help="SARIF 2.1.0 输出路径（供通用工具链消费）")
    r.add_argument("--rule", action="append", default=[],
                   help="只回放指定规则（可重复），用于证据回放")
    r.add_argument("--config", default="", help="规则配置 YAML")
    r.add_argument("--waivers", default="", help="工程豁免 YAML（默认 <repo>/waivers.yaml）")
    r.add_argument("--no-waivers", action="store_true", help="本次不加载任何豁免")
    r.add_argument("--no-llm", action="store_true",
                   help="跳过模型机理解释（默认：检测到任一厂商 API Key 就调用）")
    r.add_argument("--llm-provider", default="",
                   help="指定模型厂商（deepseek/qwen/glm/kimi/doubao）")
    r.add_argument("--llm-model", default="", help="覆盖该厂商默认模型名")
    r.set_defaults(func=cmd_review)

    f = sub.add_parser("fix", help="生成整改计划，可选 CLI 回写")
    f.add_argument("board", help="ground-truth manifest 或 .eprj3")
    f.add_argument("--plan-out", default="", help="计划 JSON 输出路径")
    f.add_argument("--plan-md", default="", help="整改清单 Markdown 输出路径")
    f.add_argument("--apply", default="", help="要回写的 .eprj3 工程路径")
    f.add_argument("--log", default="", help="回写执行日志路径")
    f.add_argument("--config", default="", help="规则配置 YAML")
    f.set_defaults(func=cmd_fix)

    e = sub.add_parser("eco", help="纯文件级 ECO：改版 → 官方格式复验（不需要桌面 GUI）")
    e.add_argument("board", help="ground-truth manifest 或 .eprj3")
    e.add_argument("--project", required=True, help="要改版的工程目录或 .eprj3")
    e.add_argument("--out", required=True, help="改版工程副本输出目录（不覆盖原件）")
    e.add_argument("--apply", action="store_true", help="写入改版副本（否则只预览提案）")
    e.add_argument("--verify-online", action="store_true",
                   help="改版后用 lceda-pro CLI 在线回读并重跑规则，给出改前/改后对照")
    e.add_argument("--report-json", default="", help="ECO 记录 JSON 输出路径")
    e.add_argument("--report-md", default="", help="ECO 记录 Markdown 输出路径")
    e.add_argument("--config", default="", help="规则配置 YAML")
    e.set_defaults(func=cmd_eco)

    d = sub.add_parser("doctor", help="CLI 版本握手")
    d.set_defaults(func=cmd_doctor)
    return p


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except BmsdouError as exc:
        print("错误：%s" % exc, file=sys.stderr)
        return 1
