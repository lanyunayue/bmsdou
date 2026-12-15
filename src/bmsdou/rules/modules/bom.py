# -*- coding: utf-8 -*-
"""BOM 裕量规则（阶段 3R）：按器件库额定参数核算实际工况裕量。

判定口径统一为「先算工况，再比额定，最后按降额线定级」；工况算不出来的一律
不判定（不猜值），由报告层标注为参数缺失。
"""
from __future__ import annotations

from typing import Any

from ..circuit import (
    is_ground, pin_net, pin_nets, rail_voltage, resolve_voltage, trace_series,
)
from ..evidence import Evidence
from ..finding import Finding
from ..registry import RuleContext, RuleDescriptor, RuleSpec

SUPPLY_PIN_NAMES = ("VCC", "VDD", "VIN", "VBAT", "VDDA", "VDD33", "VCC_IO", "VS")


def _is_supply_pin(name: str) -> bool:
    """供电脚判定：精确匹配或以 _数字 / 数字 结尾；VSS / VSSA 是地，必须排除。"""
    up = (name or "").upper()
    if not up or up.startswith("VSS"):
        return False
    for token in SUPPLY_PIN_NAMES:
        if up == token:
            return True
        if up.startswith(token) and (up[len(token):].isdigit()
                                     or up[len(token):].startswith("_")):
            return True
    return False


def _ev(board: Any, ref: str, num: str, value: str, ctx: RuleContext) -> Evidence:
    return Evidence.from_pin(board, ref, str(num), value=value,
                             command=ctx.command)


def _cap_voltage(board: Any, ctx: RuleContext) -> list[Finding]:
    derate = float(ctx.threshold("cap_derating_ratio", 0.8))
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "capacitor":
            continue
        rating = ctx.lib.get(comp.device_name, "voltage_rating")
        if not rating:
            continue
        nets = [n for n in pin_nets(board, comp.ref).values() if n]
        volts = [resolve_voltage(board, n, ctx, ctx.lib) for n in nets]
        known = [v for v in volts if v is not None]
        if len(known) < 2:
            continue
        working = abs(max(known) - min(known))
        limit = float(rating) * derate
        if working <= limit:
            continue
        findings.append(Finding(
            rule_id="bom.cap_voltage_derating",
            module="bom_margin",
            type="电容耐压裕量不足",
            title="电容工作电压超过降额上限",
            message="%s（额定 %sV）跨接在 %s 之间，工作电压 %.1fV 超过降额上限 %.1fV"
                    "（额定 %sV × %s）。"
                    % (comp.ref, rating, "/".join(nets), working, limit,
                       rating, derate),
            severity="high",
            evidences=[_ev(board, comp.ref, num, "%.1fV" % working, ctx)
                       for num in comp.pins],
        ))
    return findings


def _resistor_power(board: Any, ctx: RuleContext) -> list[Finding]:
    derate = float(ctx.threshold("resistor_derate_ratio", 0.5))
    seen: set[frozenset[str]] = set()
    findings: list[Finding] = []
    rails = [n.name for n in board.nets if rail_voltage(n.name, ctx) is not None]

    for rail in rails:
        for ref, _ in [(p.ref, p.num) for p in
                       [x for n in board.nets if n.name == rail for x in n.pins]]:
            comp = board.find_component(ref)
            if comp is None:          # 跨页器件不在本页，跳过
                continue
            if ctx.lib.class_of(comp.device_name, ref) != "resistor":
                continue
            branch = trace_series(board, rail, ctx.lib, ctx, first_ref=ref)
            if branch is None or not branch.refs:
                continue
            key = frozenset(branch.refs)
            if key in seen:
                continue
            seen.add(key)

            worst = 0.0
            detail: list[str] = []
            for member in branch.refs:
                mc = board.find_component(member)
                if mc is None:
                    continue
                power = branch.voltage_across(member, ctx.lib, board)
                current = branch.current()
                watts = current * power
                rating = float(ctx.lib.get(mc.device_name, "power_rating", 0.0) or 0.0)
                if rating <= 0:
                    continue
                ratio = watts / rating
                worst = max(worst, ratio)
                detail.append("%s %.0fmW/%.0fmW(%.0f%%)"
                              % (member, watts * 1000, rating * 1000, ratio * 100))
            if worst <= derate:
                continue
            severity = "high" if worst > 1.0 else "medium"
            findings.append(Finding(
                rule_id="bom.resistor_power",
                module="bom_margin",
                type="电阻功率超限" if severity == "high" else "电阻功率降额越线",
                title="电阻功耗超过额定降额线",
                message="串联支路 %s 电流 %.2fmA，%s；降额线 %.0f%%。"
                        % ("+".join(branch.refs), branch.current() * 1000,
                           "，".join(detail), derate * 100),
                severity=severity,
                evidences=[_ev(board, ref, num, "", ctx)
                           for ref in branch.refs
                           for num in (board.find_component(ref).pins
                                       if board.find_component(ref) else {})],
            ))
    return findings


def _tvs_clamp(board: Any, ctx: RuleContext) -> list[Finding]:
    ratio_limit = float(ctx.threshold("tvs_max_ratio", 1.5))
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "tvs":
            continue
        vbr = ctx.lib.get(comp.device_name, "vbr")
        if not vbr:
            continue
        nets = [n for n in pin_nets(board, comp.ref).values() if n]
        volts = [rail_voltage(n, ctx) for n in nets]
        working = max([v for v in volts if v is not None], default=None)
        if working is None or working <= 0:
            continue
        if float(vbr) / working <= ratio_limit:
            continue
        findings.append(Finding(
            rule_id="bom.tvs_clamp",
            module="bom_margin",
            type="TVS 钳位电压与系统不匹配",
            title="TVS 钳位电压远高于系统工作电压",
            message="%s 关断电压 %sV，保护对象最高工作电压 %.1fV，比值 %.1f 超过 %.1f，"
                    "过压时钳位点远高于系统耐压。"
                    % (comp.ref, vbr, working, float(vbr) / working, ratio_limit),
            severity="high",
            evidences=[_ev(board, comp.ref, num, "%sV" % vbr, ctx)
                       for num in comp.pins],
        ))
    return findings


def _pptc_hold(board: Any, ctx: RuleContext) -> list[Finding]:
    vbat = float(ctx.threshold("vbat_max", 14.6))
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "pptc":
            continue
        hold = ctx.lib.get(comp.device_name, "hold_voltage")
        if not hold:
            continue
        if float(hold) >= vbat:
            continue
        findings.append(Finding(
            rule_id="bom.pptc_hold_voltage",
            module="bom_margin",
            type="自恢复保险丝保持电压裕量不足",
            title="PPTC 保持电压低于系统最高工作电压",
            message="%s 保持电压 %sV，低于电池满充 %.1fV，正常充电即可能误动作。"
                    % (comp.ref, hold, vbat),
            severity="medium",
            evidences=[_ev(board, comp.ref, num, "%sV" % hold, ctx)
                       for num in comp.pins],
        ))
    return findings


def _relay_coil(board: Any, ctx: RuleContext) -> list[Finding]:
    pickup = float(ctx.threshold("relay_pickup_ratio", 0.75))
    findings: list[Finding] = []
    for comp in board.components:
        if ctx.lib.class_of(comp.device_name, comp.ref) != "relay":
            continue
        rated = ctx.lib.get(comp.device_name, "coil_voltage")
        coil_pins = ctx.lib.get(comp.device_name, "coil_pins") or ["1", "2"]
        if not rated:
            continue
        volts = []
        for num in coil_pins:
            net = pin_net(board, comp.ref, num)
            v = rail_voltage(net, ctx) if net else None
            if v is not None:
                volts.append(v)
        if not volts:
            continue
        supply = max(volts)
        need = float(rated) * pickup
        if supply >= need:
            continue
        findings.append(Finding(
            rule_id="bom.relay_coil_undervoltage",
            module="bom_margin",
            type="继电器线圈欠压驱动",
            title="继电器线圈供电低于吸合电压",
            message="%s 线圈额定 %sV，实际供电 %.1fV，低于吸合电压 %.1fV（%.0f%% 额定）。"
                    % (comp.ref, rated, supply, need, pickup * 100),
            severity="high",
            evidences=[_ev(board, comp.ref, num, "%.1fV" % supply, ctx)
                       for num in coil_pins],
        ))
    return findings


def _ic_supply(board: Any, ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []
    for comp in board.components:
        cls = ctx.lib.class_of(comp.device_name, comp.ref)
        if cls not in ("ic", "mcu", "opamp", "ldo", "dcdc"):
            continue
        vmin = ctx.lib.get(comp.device_name, "supply_min")
        vmax = ctx.lib.get(comp.device_name, "supply_max")
        if vmin is None and vmax is None:
            continue
        supply_pins = [num for num, pin in comp.pins.items()
                       if _is_supply_pin(pin.name)]
        if not supply_pins:
            continue
        worst_num, worst_v = "", None
        for num in supply_pins:
            net = pin_net(board, comp.ref, num)
            v = rail_voltage(net, ctx) if net else None
            if v is None:
                continue
            if vmin is not None and v < float(vmin) - 1e-9:
                worst_num, worst_v = num, v
                break
            if vmax is not None and v > float(vmax) + 1e-9:
                worst_num, worst_v = num, v
                break
        if worst_v is None:
            continue
        low = vmin is not None and worst_v < float(vmin)
        findings.append(Finding(
            rule_id="bom.ic_supply_range",
            module="bom_margin",
            type="IC 供电电压低于额定范围" if low else "IC 供电电压超出额定范围",
            title="IC 供电电压超出数据手册范围",
            message="%s 推荐供电 %s~%sV，实际 %.1fV（引脚 %s）。"
                    % (comp.ref, vmin, vmax, worst_v, worst_num),
            severity="high",
            evidences=[_ev(board, comp.ref, worst_num, "%.1fV" % worst_v, ctx)],
        ))
    return findings


def descriptors() -> list[RuleDescriptor]:
    return [
        RuleDescriptor(RuleSpec("bom.cap_voltage_derating", "bom_margin",
                                "电容耐压降额核对", "high"),
                       _cap_voltage, doc="docs/rules/BOM裕量.md"),
        RuleDescriptor(RuleSpec("bom.resistor_power", "bom_margin",
                                "电阻功率降额核对", "high"),
                       _resistor_power, doc="docs/rules/BOM裕量.md"),
        RuleDescriptor(RuleSpec("bom.tvs_clamp", "bom_margin",
                                "TVS 钳位匹配核对", "high"),
                       _tvs_clamp, doc="docs/rules/BOM裕量.md"),
        RuleDescriptor(RuleSpec("bom.pptc_hold_voltage", "bom_margin",
                                "PPTC 保持电压核对", "medium"),
                       _pptc_hold, doc="docs/rules/BOM裕量.md"),
        RuleDescriptor(RuleSpec("bom.relay_coil_undervoltage", "bom_margin",
                                "继电器线圈驱动核对", "high"),
                       _relay_coil, doc="docs/rules/BOM裕量.md"),
        RuleDescriptor(RuleSpec("bom.ic_supply_range", "bom_margin",
                                "IC 供电范围核对", "high"),
                       _ic_supply, doc="docs/rules/BOM裕量.md"),
    ]
