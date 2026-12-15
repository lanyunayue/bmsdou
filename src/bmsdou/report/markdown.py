# -*- coding: utf-8 -*-
"""阶段 4 · 报告渲染。

两份产物，同一份事实：
  * `report.md`  —— 人读：概览、逐条结论（带分区与证据）、模块汇总、调度日志附录
  * `report.json`—— 机读：完整结构化结果，供演示页与后续阶段直接消费

报告只呈现规则层的结构化结论，不生成任何规则层没有的判断；每条结论都带复现
命令与证据坐标，评审可以逐条回放。
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Optional

from ..agent.review import ReviewResult, LocatedFinding
from .provenance import scrub_obj, scrub_paths

MODULE_NAMES = {
    "bom_margin": "BOM 裕量",
    "topology": "拓扑网表",
    "hv_isolation": "高压隔离",
    "layout_si": "布局 SI",
    "low_power": "低功耗通路",
}
SEVERITY_NAMES = {"high": "高", "medium": "中", "low": "低"}
MODULE_ORDER = ["hv_isolation", "bom_margin", "topology", "layout_si", "low_power"]


def _ev_line(ev: Any) -> str:
    bits = ["%s.%s" % (ev.ref, ev.pin)]
    if ev.net:
        bits.append("网络 %s" % ev.net)
    if ev.x is not None and ev.y is not None:
        bits.append("坐标 (%g, %g)" % (ev.x, ev.y))
    if ev.value:
        bits.append("数值 %s" % ev.value)
    return "·".join(bits)


def render_markdown(result: ReviewResult, meta: Optional[dict[str, Any]] = None) -> str:
    meta = meta or {}
    s = result.summary()
    prov = meta.get("provenance") or {}
    lines: list[str] = []
    add = lines.append

    add("# Bmsdou 设计风险前置筛查报告 · %s" % s["board"])
    add("")
    add("> 数据来源：%s" % meta.get("source", "原理图结构化数据（ground-truth manifest）"))
    add("> 生成时间：%s ｜ 规则引擎：%s" % (
        meta.get("generated_at", time.strftime("%Y-%m-%d %H:%M")),
        meta.get("version", "")))
    if prov.get("rulesetSha256"):
        add("> 规则集指纹：`sha256:%s` ｜ 输入指纹：`sha256:%s`"
            % (prov.get("rulesetSha256", "")[:16],
               (prov.get("inputSha256") or "n/a")[:16]))
    add("> 复算命令：`%s`" % meta.get(
        "command", "python -m bmsdou review <board> --out reports/"))
    llm = meta.get("llm") or {}
    if llm.get("status") == "ok":
        add("> 模型解释：%s / %s ｜ 成功（解释 %d 条结论，%d 字）｜ 结论由规则引擎判定，模型不改结论"
            % (llm.get("provider", ""), llm.get("model", ""),
               llm.get("findings", 0), llm.get("chars", 0)))
    elif llm.get("status") == "skipped":
        add("> 模型解释：跳过（%s）｜ 规则结论不受影响" % llm.get("reason", ""))
    elif llm.get("status") == "failed":
        add("> 模型解释：%s / %s ｜ 失败（%s），已降级为规则结论"
            % (llm.get("provider", ""), llm.get("model", ""), llm.get("reason", "")))
    add("")

    # ---- 一、概览
    add("## 一、结论概览")
    add("")
    add("这块板共 **%d** 条结论：高危 %d、中危 %d、低危 %d；按「同一处电路、多个后果」合并后为 "
        "**%d** 个风险簇，其中高危簇 %d 个。"
        % (s["total"], s["high"], s["medium"], s["low"], s["clusters"], s["clusterHigh"]))
    add("")
    add("- 板级规模：%d 器件 / %d 网络 / %d 引脚 / %d 个 NC 标记"
        % (result.profile.component_count, result.profile.net_count,
           result.profile.pin_count, result.profile.no_connect_count))
    add("- 调度：%d 条规则参与判定，%d 条按适用性跳过（理由见附录）"
        % (s["rulesRun"], s["rulesSkipped"]))
    if result.profile.rails:
        add("- 电源轨：%s" % "、".join(
            "%s %.1fV" % (k, v) for k, v in sorted(result.profile.rails.items())))
    if result.profile.isolated_grounds:
        add("- 独立地：%s" % "、".join(result.profile.isolated_grounds))
    if s["zones"]:
        add("- 分区分布：%s" % "、".join("%s 区 %d 条" % (z, n)
                                        for z, n in sorted(s["zones"].items())))
    if s.get("waived"):
        add("- 工程豁免：**%d** 条结论已被工程接受（有责任人与到期日，见第五章），"
            "仍计入上列统计，不会凭空消失" % s["waived"])
    if s["rejectedOverrides"]:
        add("- **配置越权已拦截**：%s" % "；".join(s["rejectedOverrides"]))
    add("")

    # ---- 二、逐条结论
    add("## 二、结论明细")
    add("")
    if not result.located:
        add("本次筛查未发现规则可判定的风险。")
        add("")
    modules_present = [m for m in MODULE_ORDER
                      if any(i.finding.module == m for i in result.located)]
    for module in modules_present:
        items = [i for i in result.located if i.finding.module == module]
        add("### %s（%d 条）" % (MODULE_NAMES.get(module, module), len(items)))
        add("")
        for idx, item in enumerate(items, start=1):
            f = item.finding
            loc = item.location
            tag = SEVERITY_NAMES.get(f.severity, f.severity)
            if item.waived:
                tag += "·已豁免"
            add("**%d. [%s] %s**" % (idx, tag, f.title))
            add("")
            add("- 判定：%s" % f.message)
            add("- 位置：%s 区（%s）%s" % (loc.zone, loc.zoneLabel,
                                        ("·%s.%s" % (loc.ref, loc.pin)) if loc.ref else ""))
            if f.evidences:
                add("- 证据：")
                for ev in f.evidences:
                    add("  - %s" % _ev_line(ev))
            if f.confidence != "deterministic":
                add("- 置信度：%s（证据不足，待人工复核）" % f.confidence)
            if item.waived:
                add("- 豁免：%s" % item.waiver.line())
            add("- 规则：`%s`" % f.rule_id)
            if f.evidences and f.evidences[0].command:
                add("- 复现：`%s`" % f.evidences[0].command)
            add("")

    # ---- 三、风险簇
    add("## 三、风险簇（同一处电路的多个后果）")
    add("")
    if not result.clusters:
        add("无。")
        add("")
    for c in result.clusters:
        add("- **%s [%s] %s** — 位号 %s；分区 %s；涉及规则 %s"
            % (c.cluster_id, SEVERITY_NAMES.get(c.severity, c.severity), c.title,
               "、".join(c.refs) or "-", "、".join(c.zones) or "-",
               "、".join("`%s`" % f.rule_id for f in c.findings)))
    add("")

    # ---- 四、调度日志
    add("## 四、调度日志（附录）")
    add("")
    add("规则按适用性筛选后执行；跳过必须写明理由，未登记适用条件的规则一律照跑。")
    add("")
    add("```")
    add(result.plan.to_text())
    add("```")
    add("")

    # ---- 五、豁免与拦截（有内容才写）
    if result.waivers or result.waiverRejected or result.waiverWarnings:
        add("## 五、工程豁免与越权拦截")
        add("")
        if result.waivers:
            add("生效豁免 %d 条（结论仍在明细里，只是标记为工程已接受）："
                % len(result.waivers))
            for w in result.waivers:
                add("- `%s` · 位号 %s —— %s" % (w.rule_id, w.ref, w.line()))
            add("")
        if result.waiverRejected:
            add("被拒的豁免 %d 条（安全关键 / 高危 / 缺字段，一律不生效）："
                % len(result.waiverRejected))
            for msg in result.waiverRejected:
                add("- %s" % msg)
            add("")
        if result.waiverWarnings:
            add("豁免状态提示：")
            for msg in result.waiverWarnings:
                add("- %s" % msg)
            add("")

    if llm.get("text"):
        add("## 附录 · 模型机理解释（仅解释，不改结论）")
        add("")
        add("> 模型：%s / %s ｜ 只基于上列已判定结论与证据生成；结论、数字、位号均来自规则引擎。"
            % (llm.get("provider", ""), llm.get("model", "")))
        add("")
        add(str(llm["text"]).strip())
        add("")

    add("---")
    add("")
    add("本报告只做静态图纸筛查，不替代测试台实测、热/EMC 仿真与安规认证；"
        "整改建议须由工程师确认后执行。")
    return scrub_paths("\n".join(lines))


def write_reports(result: ReviewResult, outdir: str,
                  meta: Optional[dict[str, Any]] = None,
                  stem: str = "report") -> dict[str, str]:
    """把 Markdown 与 JSON 两份报告写到 outdir，返回路径。"""
    meta = meta or {}
    os.makedirs(outdir, exist_ok=True)
    md_path = os.path.join(outdir, stem + ".md")
    json_path = os.path.join(outdir, stem + ".json")
    with open(md_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(render_markdown(result, meta))
    data = result.to_dict()
    if meta.get("provenance"):
        data["provenance"] = meta["provenance"]
    if meta.get("llm"):
        data["llm"] = {k: v for k, v in meta["llm"].items()}
    data = scrub_obj(data)
    with open(json_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return {"markdown": md_path, "json": json_path}


def load_json_report(path: str) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
