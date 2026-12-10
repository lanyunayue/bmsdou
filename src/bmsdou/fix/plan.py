# -*- coding: utf-8 -*-
"""阶段 4 · 整改建议与变更计划。

三件事，按顺序做，缺一不可：
  1. **提建议**：每条结论给出可执行动作。能靠换型号解决的就给具体型号，靠改结构
     的写清动作与参数要求（不编造型号）。
  2. **干跑验证**：在内存里的板模型上把替换应用一遍，重新跑规则——必须满足
     「该条结论消失」且「不新增同等级以上结论」，否则降级为人工动作并写明原因。
  3. **出计划**：`FixPlan` 可序列化成 JSON，交给 CLI 回写层执行，也供人直接读。

原则：宁可给人工动作，也不给一条「看着能修、改完还在」的假建议。
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Optional

from ..rules.config import RuleConfig
from ..rules.engine import RuleEngine
from ..rules.finding import Finding
from ..rules.modules import all_descriptors

SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1}


@dataclass
class ChangeOp:
    op_id: str
    kind: str                 # replace_part / manual
    ref: str
    action: str               # 人话动作
    rule_ids: list[str] = field(default_factory=list)
    from_part: str = ""
    to_part: str = ""
    requirement: str = ""     # 改结构类：参数要求
    basis: str = ""           # 工程依据
    verified: bool = False    # 干跑验证是否通过
    note: str = ""            # 验证结论 / 失败原因
    alternatives: list[str] = field(default_factory=list)  # 备选型号（回写时按序尝试）

    def to_dict(self) -> dict[str, Any]:
        out = {
            "opId": self.op_id, "kind": self.kind, "ref": self.ref,
            "action": self.action, "ruleIds": list(self.rule_ids),
            "fromPart": self.from_part, "toPart": self.to_part,
            "requirement": self.requirement, "basis": self.basis,
            "verified": self.verified, "note": self.note,
        }
        if self.alternatives:
            out["alternatives"] = list(self.alternatives)
        return out


@dataclass
class FixPlan:
    board: str
    ops: list[ChangeOp] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def auto_count(self) -> int:
        return sum(1 for o in self.ops if o.kind == "replace_part" and o.verified)

    @property
    def manual_count(self) -> int:
        return sum(1 for o in self.ops if o.kind == "manual")

    def to_dict(self) -> dict[str, Any]:
        return {"board": self.board, "autoOps": self.auto_count,
                "manualOps": self.manual_count, "notes": list(self.notes),
                "ops": [o.to_dict() for o in self.ops]}

    def to_markdown(self) -> str:
        lines = ["# 整改建议清单 · %s" % self.board, ""]
        lines.append("可自动回写 %d 条（已干跑验证），需人工整改 %d 条。"
                     % (self.auto_count, self.manual_count))
        lines.append("")
        if self.notes:
            for n in self.notes:
                lines.append("> %s" % n)
            lines.append("")
        lines.append("## 可自动回写（换型号，已干跑验证）")
        lines.append("")
        auto = [o for o in self.ops if o.kind == "replace_part" and o.verified]
        if not auto:
            lines.append("无。")
        for op in auto:
            lines.append("- **%s** %s → %s：%s" % (op.ref, op.from_part, op.to_part,
                                                  op.action))
            lines.append("  - 依据：%s" % op.basis)
            lines.append("  - 验证：%s" % op.note)
        lines.append("")
        lines.append("## 需人工整改（结构 / 参数变更）")
        lines.append("")
        manual = [o for o in self.ops if o.kind == "manual"]
        if not manual:
            lines.append("无。")
        for op in manual:
            lines.append("- **%s**：%s" % (op.ref or "板级", op.action))
            if op.requirement:
                lines.append("  - 要求：%s" % op.requirement)
            if op.basis:
                lines.append("  - 依据：%s" % op.basis)
            if op.note:
                lines.append("  - 备注：%s" % op.note)
        return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 候选筛选
def _series(model: str) -> str:
    """取型号家族前缀（到第一个数字前），用于优先挑同系列封装兼容件。"""
    out = []
    for ch in model:
        if ch.isdigit():
            break
        out.append(ch)
    return "".join(out).strip("-/ ").lower()


def _candidates(cls: str, target_net_v: Optional[float], current: dict[str, Any],
                ctx: Any, ref_part: str = "") -> list[tuple[str, str]]:
    """同类别里满足「关键参数更优」的候选型号：(型号, 理由)。"""
    lib = ctx.lib
    vbat = float(ctx.threshold("vbat_max", 14.6))
    derate = float(ctx.threshold("cap_derating_ratio", 0.8))
    pderate = float(ctx.threshold("resistor_derate_ratio", 0.5))
    tvr = float(ctx.threshold("tvs_max_ratio", 1.5))
    out: list[tuple[str, str]] = []
    for model in lib.models(cls):
        spec = lib.spec(model)
        if cls == "tvs":
            vbr = float(spec.get("vbr") or 0)
            if vbr and vbat * 1.02 <= vbr <= vbat * tvr:
                out.append((model, "关断电压 %.0fV 贴近 %.1fV 母线，比值 %.2f 落在 1.0–%.1f"
                            % (vbr, vbat, vbr / vbat, tvr)))
        elif cls == "pptc":
            hold = float(spec.get("hold_voltage") or 0)
            if hold >= vbat:
                # 不许顺手把保持电流改小：保护点一变，等于换了另一颗保险丝
                cur_i, new_i = current.get("hold_current"), spec.get("hold_current")
                if cur_i is not None and new_i is not None \
                        and float(new_i) < float(cur_i):
                    continue
                out.append((model, "保持电压 %.1fV ≥ 母线 %.1fV" % (hold, vbat)))
        elif cls == "ic":
            vmin, vmax = spec.get("supply_min"), spec.get("supply_max")
            if vmin is None or vmax is None or target_net_v is None:
                continue
            if float(vmin) <= target_net_v <= float(vmax):
                out.append((model, "供电范围 %.2f–%.2fV 覆盖板载 %.1fV"
                            % (float(vmin), float(vmax), target_net_v)))
        elif cls == "capacitor":
            cap = spec.get("capacitance")
            vrate = spec.get("voltage_rating")
            if not cap or not vrate or not current.get("capacitance"):
                continue
            if abs(float(cap) - float(current["capacitance"])) < 1e-12 \
                    and float(vrate) >= (target_net_v or 0) / derate:
                out.append((model, "同容值 %.3gF，耐压 %.0fV 覆盖 %.1fV×%.1f 降额要求"
                            % (float(cap), float(vrate), target_net_v or 0, 1 / derate)))
        elif cls == "resistor":
            if not current.get("resistance"):
                continue
            r = spec.get("resistance")
            p = spec.get("power_rating")
            if r is None or p is None:
                continue
            if abs(float(r) - float(current["resistance"])) < 1e-9 \
                    and float(p) > float(current.get("power_rating") or 0):
                out.append((model, "同阻值 %.0fΩ，额定功率 %.2fW 高于原件 %.2fW"
                            % (float(r), float(p), float(current.get("power_rating") or 0))))
        elif cls == "relay":
            coil = spec.get("coil_voltage")
            if coil and target_net_v and float(coil) * 0.75 <= target_net_v:
                out.append((model, "线圈额定 %.0fV 可由 %.1fV 驱动"
                            % (float(coil), target_net_v)))
    if cls == "pptc" and current.get("hold_current"):
        cur_i = float(current["hold_current"])
        fam = _series(ref_part)

        def rank(item: tuple[str, str]) -> tuple:
            spec = lib.spec(item[0])
            return (0 if fam and _series(item[0]) == fam else 1,
                    abs(float(spec.get("hold_current") or 0) - cur_i), item[0])
        out.sort(key=rank)
    elif ref_part and cls in ("tvs", "ic"):
        # 同系列优先：EDA 换型要求符号几何一致，同系列才可能过符号校验
        fam = _series(ref_part)
        out.sort(key=lambda x: (0 if fam and _series(x[0]) == fam else 1, x[0]))
    else:
        out.sort(key=lambda x: x[0])
    return out


# ---------------------------------------------------------------- 干跑验证
def _engine(config: Optional[RuleConfig]) -> RuleEngine:
    engine = RuleEngine(config=config or RuleConfig())
    for desc in all_descriptors():
        engine.register(desc)
    return engine


def _signature(findings: list[Finding]) -> set[tuple[str, frozenset]]:
    out = set()
    for f in findings:
        pins = frozenset((e.ref, str(e.pin)) for e in f.evidences)
        out.add((f.rule_id, pins))
    return out


_VALUE_KEYS = {"resistor": ("resistance", 0.001), "capacitor": ("capacitance", 0.01),
               "inductor": ("inductance", 0.01)}


def _functional_break(cls: str, old_spec: dict[str, Any],
                      new_spec: dict[str, Any]) -> str:
    """标称值改变属于功能变更，不在自动回写范围（会悄悄改电路工作点）。"""
    if cls not in _VALUE_KEYS:
        return ""
    key, rel = _VALUE_KEYS[cls]
    old_v, new_v = old_spec.get(key), new_spec.get(key)
    if old_v is None or new_v is None:
        return ""
    if abs(float(old_v) - float(new_v)) > abs(float(old_v)) * rel + 1e-12:
        return "标称 %s 由 %s 变 %s，属功能变更，不能自动替换" % (key, old_v, new_v)
    return ""


def dry_run(board: Any, ref: str, new_part: str, rule_ids: list[str],
            config: Optional[RuleConfig] = None) -> tuple[bool, str]:
    """在模型副本上换型号并复跑规则，只校验「要修的这几条」。

    通过条件：
      * 标称值不变（同阻值 / 同容值），只允许额定参数升级；
      * 引脚数一致；
      * 目标规则在 ref 上的结论全部消失；
      * 全板不新增任何结论（按 规则+引脚 签名比对），避免「修一条、炸三条」。
    """
    before_board = board
    after_board = copy.deepcopy(board)
    comp = after_board.component(ref)
    old_part = comp.device_name
    engine = _engine(config)
    ctx = engine.ctx
    cls = ctx.lib.class_of(old_part, ref)

    broken = _functional_break(cls, ctx.lib.spec(old_part), ctx.lib.spec(new_part))
    if broken:
        return False, broken

    pins_old = ctx.lib.get(old_part, "pins")
    pins_new = ctx.lib.get(new_part, "pins")
    if pins_old is not None and pins_new is not None and int(pins_old) != int(pins_new):
        return False, "引脚数不一致（%s→%s），替换会破坏网络映射" % (pins_old, pins_new)

    comp.device_name = new_part
    before = engine.run(before_board)
    after = engine.run(after_board)

    targets = {s for s in _signature(before)
               if s[0] in rule_ids and any(p[0] == ref for p in s[1])}
    if not targets:
        return False, "未在原件上定位到待修结论，跳过自动替换"
    after_sig = _signature(after)
    still = targets & after_sig
    if still:
        return False, "换型号后仍命中 %d 条（%s），该替代不解决问题" % (
            len(still), "、".join(sorted({s[0] for s in still})))
    added = after_sig - _signature(before)
    if added:
        return False, "换型号后新增 %d 条结论（%s），引入新风险" % (
            len(added), "、".join(sorted({s[0] for s in added})))
    return True, "干跑通过：目标 %d 条结论消失，未新增结论" % len(targets)


# ---------------------------------------------------------------- 主流程
def _basis(rule_id: str) -> str:
    return {
        "bom.cap_voltage_derating": "电容按额定电压 80% 降额使用（电源设计通行降额惯例）",
        "bom.resistor_power": "电阻功耗不超过额定 50%（降额线），超额定即超限",
        "bom.tvs_clamp": "TVS 关断电压应贴近系统最高工作电压，比值 1.0–1.5",
        "bom.pptc_hold_voltage": "PPTC 保持电压必须高于系统最高工作电压",
        "bom.relay_coil_undervoltage": "线圈驱动电压不低于额定的 75%",
        "bom.ic_supply_range": "供电电压须落在数据手册推荐范围内",
        "isolation.hv_divider_single_resistor": "IEC 60664-1：高压分压上臂应串联多颗电阻分摊压降",
    }.get(rule_id, "按规则机理文档 docs/rules/ 对应条目")


def _manual_action(finding: Finding, ctx: Any) -> tuple[str, str]:
    """结构类问题的动作与参数要求（人话，可直接抄进整改单）。"""
    rid = finding.rule_id
    table = {
        "bom.cap_voltage_derating":
            ("换用耐压更高的同容值电容",
             "额定耐压 ≥ 18V（14.6V ÷ 0.8 降额），同容值同封装可容纳"),
        "bom.resistor_power":
            ("换用更大额定功率的同类电阻，或调整阻值把支路电流降下来",
             "功耗 ≤ 额定 50%；0603 为 100mW，本处需 ≥320mW 或改串并联分摊"),
        "bom.ic_supply_range":
            ("换用供电范围覆盖板载电压的同类器件，或调整该器件供电轨",
             "供电电压落在数据手册推荐范围内；引脚映射须逐一核对"),
        "low_power.divider_always_on":
            ("在分压下臂串入门控 MOS（或改高阻分压），休眠时断开分压支路",
             "休眠静态电流 ≤ 1mA；门控管漏电 ≤ 1µA"),
        "low_power.led_always_on":
            ("指示灯改由 MCU GPIO 经三极管/MOS 驱动，禁止直挂母线",
             "单灯电流 ≤ 5mA，关断漏电 ≤ 1µA"),
        "low_power.opto_input_always_on":
            ("光耦输入侧串入门控开关，或改为由 GPIO 直接驱动",
             "关断时输入侧电流 ≤ 10µA"),
        "low_power.relay_freewheel_missing":
            ("线圈两端并联续流二极管（阴极接线圈电源侧），或把驱动器 COM 接到线圈电源",
             "二极管反向耐压 ≥ 2×线圈电压，正向电流 ≥ 线圈电流"),
        "low_power.ldo_dropout":
            ("母线取电改用同步 buck（如 TPS54302），或降低 LDO 输入电压",
             "压差 ≤ 5V；效率 ≥ 80%"),
        "low_power.unused_opamp_channel":
            ("未用通道按跟随器处理：IN+ 接地、IN- 接 OUT",
             "输入固定电平，输出不悬空"),
        "isolation.opto_common_ground":
            ("光耦输出侧改用独立地，两侧地只在隔离栅外单点汇合",
             "IEC 60664-1 电气间隙/爬电距离按工作电压查表满足"),
        "isolation.shunt_common_ground":
            ("采样回流拆为独立 SHUNT_GND，经 0Ω 单点接到系统地（星型接地）",
             "功率回流与 MCU 地分离，单点汇合"),
        "isolation.relay_contact_domain":
            ("继电器触点侧与线圈侧划分隔离区并开槽",
             "按触点工作电压留足爬电距离与电气间隙"),
        "isolation.comm_interface_uninsulated":
            ("对外通信接口加隔离收发器或隔离电源",
             "接口地与高压回流地之间不得直连"),
        "isolation.hv_divider_single_resistor":
            ("高压分压上臂改为两颗及以上电阻串联",
             "单颗承受压降 ≤ 母线 1/2；两端爬电距离按 IEC 60664-1 校核"),
        "layout.kelvin_missing":
            ("分流电阻改四端开尔文接法，采样从 sense 脚单独引线",
             "采样线与功率铜箔分离，采样点位于焊盘内缘"),
        "layout.diff_amp_missing":
            ("运放输入端加差分网络（匹配电阻 + 差分电容）",
             "电阻配对误差 ≤ 0.1%，共模抑制 ≥ 60dB"),
        "layout.can_termination":
            ("终端电阻改为 120Ω±5%（或按节点数调整）",
             "阻值 114–126Ω，功率 ≥ 0.25W"),
        "layout.crystal_load_caps":
            ("晶振两脚各配一颗对地负载电容",
             "按 CL 计算容值：C = 2×(CL − Cstray)"),
        "layout.adc_rc_filter":
            ("ADC 采样线串入 RC 低通（典型 1kΩ + 100nF）",
             "截止频率 ≥ 10× 采样率，电阻 ≤ 10kΩ"),
        "topology.critical_pin_unconnected":
            ("补齐关键引脚处理：复位脚上拉 + 电容、BOOT 脚按启动模式下拉/上拉、"
             "驱动器 COM 接线圈电源、收发器模式脚固定电平",
             "按器件数据手册应用笔记配置，不得悬空"),
        "topology.crystal_gnd_unconnected":
            ("晶振外壳地脚接到地", "两脚均接地，就近单点"),
        "topology.driver_series_resistor":
            ("MCU 与驱动器输入之间串入 1kΩ 限流电阻", "阻值 470Ω–2.2kΩ"),
        "topology.single_pin_net":
            ("清理单端网络或补齐连接", "网络至少两点连接"),
        "topology.duplicate_ref":
            ("修正重复位号", "位号全页唯一"),
        "bom.relay_coil_undervoltage":
            ("线圈改由母线电压驱动（配 12V 线圈）或换低压线圈型号",
             "线圈电压 ≥ 额定 75%"),
    }
    return table.get(rid, ("按机理文档整改", "见 docs/rules/ 对应条目"))


def build_plan(result: Any, board: Any, config: Optional[RuleConfig] = None,
               ctx: Any = None) -> FixPlan:
    """按审查结果生成变更计划（含干跑验证）。"""
    engine = _engine(config)
    ctx = ctx or engine.ctx
    plan = FixPlan(board=result.profile.name)
    if not result.located:
        plan.notes.append("本次筛查无结论，无需整改。")
        return plan

    seen: dict[str, ChangeOp] = {}
    for item in result.located:
        f = item.finding
        ref = f.evidences[0].ref if f.evidences else ""
        # 同一器件上可能同时有选型问题与结构问题，必须分开出动作，不能合并成一条。
        key = "%s|%s" % (ref or "board", f.rule_id)
        if key in seen:
            continue

        op: Optional[ChangeOp] = None
        if ref:
            comp = board.component(ref)
            cls = ctx.lib.class_of(comp.device_name, ref)
            net_v = None
            for ev in f.evidences:
                if ev.net:
                    from ..rules.circuit import rail_voltage
                    v = rail_voltage(ev.net, ctx)
                    if v:
                        net_v = v
                        break
            current = ctx.lib.spec(comp.device_name)
            passed: list[str] = []
            first_why, first_note = "", ""
            for model, why in _candidates(cls, net_v, current, ctx,
                                          comp.device_name)[:3]:
                ok, note = dry_run(board, ref, model, [f.rule_id], config)
                if not ok:
                    plan.notes.append("%s → %s 未通过：%s" % (ref, model, note))
                    continue
                passed.append(model)
                if not first_why:
                    first_why, first_note = why, note
            if passed:
                op = ChangeOp(
                    op_id="", kind="replace_part", ref=ref,
                    action="把 %s 由 %s 换为 %s（%s）"
                           % (ref, comp.device_name, passed[0], first_why),
                    rule_ids=[f.rule_id], from_part=comp.device_name, to_part=passed[0],
                    basis=_basis(f.rule_id), verified=True, note=first_note,
                    alternatives=passed[1:])

        if op is None:
            action, req = _manual_action(f, ctx)
            op = ChangeOp(op_id="", kind="manual", ref=ref, action=action,
                          rule_ids=[f.rule_id], requirement=req,
                          basis=_basis(f.rule_id),
                          note="结构 / 参数变更，需工程师在原理图上人工执行")
            if ref:
                comp = board.component(ref)
                op.from_part = comp.device_name
        seen[key] = op

    ops = sorted(seen.values(), key=lambda o: (o.kind != "replace_part", o.ref))
    for idx, op in enumerate(ops, start=1):
        op.op_id = "F%02d" % idx
    plan.ops = ops
    return plan
