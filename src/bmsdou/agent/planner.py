# -*- coding: utf-8 -*-
"""阶段 4 · 规则适用性调度（planner）。

调度器的职责不是「多跑几条」，而是**该跑的跑、不该跑的明确不跑并说明理由**。
每条规则的适用条件写在 `REQUIREMENTS` 里，条件不满足就跳过，跳过原因进调度
日志，评审能一眼看出「是没风险」还是「这块板根本没有这类器件」。

口径约定：
  * 未在 `REQUIREMENTS` 登记的规则一律照跑（漏跑比多跑危险，跳过必须显式）；
  * 模块开关与安规锁仍由 rules 层负责，本层不重复实现；
  * 调度日志按执行顺序编号，可直接贴进报告附录。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from ..rules.registry import RuleDescriptor

# rule_id -> 必须同时具备的画像标签；空元组表示无条件适用。
REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "bom.cap_voltage_derating": ("capacitor",),
    "bom.resistor_power": ("resistor",),
    "bom.tvs_clamp": ("tvs",),
    "bom.pptc_hold_voltage": ("pptc",),
    "bom.relay_coil_undervoltage": ("relay",),
    "bom.ic_supply_range": ("ic",),

    "topology.critical_pin_unconnected": ("mcu",),
    "topology.crystal_gnd_unconnected": ("crystal",),
    "topology.driver_series_resistor": ("driver", "mcu"),
    "topology.single_pin_net": (),
    "topology.duplicate_ref": (),

    "isolation.opto_common_ground": ("opto",),
    "isolation.shunt_common_ground": ("shunt",),
    "isolation.relay_contact_domain": ("relay", "hv"),
    "isolation.comm_interface_uninsulated": ("connector", "shunt"),
    "isolation.hv_divider_single_resistor": ("hv", "resistor"),

    "layout.kelvin_missing": ("shunt",),
    "layout.diff_amp_missing": ("shunt", "opamp"),
    "layout.can_termination": ("can",),
    "layout.crystal_load_caps": ("crystal",),
    "layout.adc_rc_filter": ("mcu",),

    "low_power.divider_always_on": ("resistor",),
    "low_power.led_always_on": ("led",),
    "low_power.opto_input_always_on": ("opto",),
    "low_power.relay_freewheel_missing": ("relay",),
    "low_power.ldo_dropout": ("ldo",),
    "low_power.unused_opamp_channel": ("opamp",),
}

TAG_NAMES = {
    "resistor": "电阻", "capacitor": "电容", "inductor": "电感", "led": "指示灯",
    "diode": "二极管", "tvs": "TVS", "pptc": "自恢复保险丝", "relay": "继电器",
    "ic": "集成电路", "mcu": "MCU", "opamp": "运放", "driver": "驱动器",
    "opto": "光耦", "crystal": "晶振", "ldo": "线性稳压", "dcdc": "开关电源",
    "mosfet": "MOSFET", "connector": "连接器", "shunt": "分流电阻",
    "hv": "高压域", "can": "CAN 总线", "split_ground": "独立采样地",
    "power_supply": "稳压电源",
}


@dataclass
class PlanStep:
    seq: int
    rule_id: str
    module: str
    severity: str
    decision: str          # run / skip
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {"seq": self.seq, "ruleId": self.rule_id, "module": self.module,
                "severity": self.severity, "decision": self.decision,
                "reason": self.reason}


@dataclass
class Plan:
    steps: list[PlanStep]
    selected: list[RuleDescriptor]

    @property
    def run_count(self) -> int:
        return sum(1 for s in self.steps if s.decision == "run")

    @property
    def skip_count(self) -> int:
        return sum(1 for s in self.steps if s.decision == "skip")

    def to_dict(self) -> dict[str, Any]:
        return {"runCount": self.run_count, "skipCount": self.skip_count,
                "steps": [s.to_dict() for s in self.steps]}

    def to_text(self) -> str:
        lines = []
        for s in self.steps:
            mark = "RUN " if s.decision == "run" else "SKIP"
            lines.append("%02d %s %-42s %-6s %s"
                         % (s.seq, mark, s.rule_id, s.severity, s.reason))
        return "\n".join(lines)


def _missing(profile: Any, needs: Iterable[str]) -> list[str]:
    return [tag for tag in needs if not profile.has(tag)]


def build_plan(profile: Any, descriptors: list[RuleDescriptor]) -> Plan:
    steps: list[PlanStep] = []
    selected: list[RuleDescriptor] = []
    for idx, desc in enumerate(descriptors, start=1):
        spec = desc.spec
        declared = spec.rule_id in REQUIREMENTS
        needs = REQUIREMENTS.get(spec.rule_id, ())
        missing = _missing(profile, needs)
        if missing:
            names = "、".join(TAG_NAMES.get(t, t) for t in missing)
            steps.append(PlanStep(idx, spec.rule_id, spec.module, spec.severity,
                                  "skip", "板上不存在%s，判定前提不成立" % names))
            continue
        if declared and needs:
            reason = "板上具备%s，判定前提成立" % "、".join(
                TAG_NAMES.get(t, t) for t in needs)
        elif declared:
            reason = "无条件适用规则"
        else:
            reason = "未登记适用条件，按默认照跑（跳过必须显式声明）"
        steps.append(PlanStep(idx, spec.rule_id, spec.module, spec.severity,
                              "run", reason))
        selected.append(desc)
    return Plan(steps=steps, selected=selected)
