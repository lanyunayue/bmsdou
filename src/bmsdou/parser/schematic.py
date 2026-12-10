# -*- coding: utf-8 -*-
"""阶段 2 解析层 · 在线回读解析（CLI 会话 -> Board 模型）。

只读路径，不在工程上写任何数据：
  1. 回读器件清单 + 引脚几何（位号 / 器件名 / 坐标 / 引脚朝向）；
  2. 回读网表 JSON（引脚 -> 网络）；
  3. 组装统一 `Board` 模型；线体几何从导线图元回读，取不到时留空并在 verify 标注。

JS 调用组合沿用阶段 1 已实测通过的 API（`sch_PrimitiveComponent.getAll` /
`sch_SourcePrimitiveComponent.get` / `sch_SourcePin.getGeometry` /
`sch_Netlist.getNetlist` / `sch_PrimitiveWire.getAll`）。
"""
from __future__ import annotations

import json
from typing import Any, Optional

from ..errors import ParseFailure
from ..models import Board, Component, Net, NetPin, Pin, Point, Wire

JS_READ_COMPONENTS = """
const A = __CLI__.args;
const ID = {projectId: A.projectId, schematicName: A.schematic, pageName: A.page};
const out = {ok: true, components: {}};
// 画布里器件名常是表达式（如 "={Manufacturer Part}"），必须按优先级取真实型号
function pickName(props, c, detail) {
  const cand = [props["Manufacturer Part"], props["Supplier Part"],
                props.DeviceName, props["Device Name"], c.name, detail.name];
  for (const v of cand) {
    const s = (v === null || v === undefined) ? "" : String(v).trim();
    if (s && s.charAt(0) !== "=") { return s; }
  }
  return "";
}
try {
  // 文档激活存在竞态：openDocument 返回标签 ≠ 画布就绪，枚举前重试激活等待
  let comps = [];
  let lastErr = "";
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const tab = await eda.dmt_EditorControl.openDocument(A.pageUuid);
      if (tab) await eda.dmt_EditorControl.waitForDocumentReady(tab);
      await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 30000});
      comps = await eda.sch_PrimitiveComponent.getAll('part');
      lastErr = "";
      break;
    } catch (e) { lastErr = String(e && e.message || e); }
  }
  if (lastErr) { out.ok = false; out.error = lastErr; return out; }
  for (const c of comps) {
    const pid = c.getState_PrimitiveId();
    const g = await eda.sch_SourcePrimitiveComponent.get(
      Object.assign({}, ID, {primitiveId: pid}));
    const detail = (g && g.value) || {};
    const props = detail.properties || {};
    const geo = await eda.sch_SourcePin.getGeometry(Object.assign({}, ID, {primitiveId: pid}));
    const pins = {};
    for (const p of ((geo && geo.value) || [])) {
      pins[String(p.pinNumber)] = {
        pinId: p.pinId, x: p.x, y: p.y, side: p.side, name: p.pinName
      };
    }
    out.components[pid] = {
      designator: props.Designator || c.designator || "",
      deviceName: pickName(props, c, detail),
      lcsc: String(props["Supplier Part"] || ""),
      x: (c.x !== undefined ? c.x : detail.x),
      y: (c.y !== undefined ? c.y : detail.y),
      rotation: c.rotation || detail.rotation || 0,
      mirror: !!(c.mirror || detail.mirror),
      props: props, pins: pins
    };
  }
} catch (e) { out.ok = false; out.error = String(e && e.message || e); }
return out;
"""

JS_READ_NETLIST = """
const out = {ok: true, netlist: null};
try {
  out.netlist = (await eda.sch_Netlist.getNetlist()) || null;
} catch (e) { out.ok = false; out.error = String(e && e.message || e); }
return out;
"""

JS_READ_WIRES = """
const A = __CLI__.args;
const out = {ok: true, wires: []};
try {
  let ws = [];
  let lastErr = "";
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const tab = await eda.dmt_EditorControl.openDocument(A.pageUuid);
      if (tab) await eda.dmt_EditorControl.waitForDocumentReady(tab);
      await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 30000});
      ws = await eda.sch_PrimitiveWire.getAll();
      lastErr = "";
      break;
    } catch (e) { lastErr = String(e && e.message || e); }
  }
  if (lastErr) { out.ok = false; out.error = lastErr; return out; }
  for (const w of ws) {
    out.wires.push({net: w.getState_Net(), id: w.getState_PrimitiveId()});
  }
} catch (e) { out.ok = false; out.error = String(e && e.message || e); }
return out;
"""


def _coerce_netlist(netlist: Any) -> dict[str, Any]:
    """getNetlist 真机返回 JSON 字符串，离线/mock 可能直接给 dict；统一归一成对象。"""
    if isinstance(netlist, str):
        try:
            netlist = json.loads(netlist)
        except json.JSONDecodeError as e:
            raise ParseFailure("网表不是合法 JSON: %s" % e)
    if not isinstance(netlist, dict):
        raise ParseFailure("网表不是对象: %r" % type(netlist).__name__)
    return netlist


def _netlist_to_nets(netlist: Any) -> tuple[list[Net], dict[str, dict[str, str]]]:
    """网表 JSON -> Net 列表 + {designator: {pin: net}} 映射。"""
    netlist = _coerce_netlist(netlist)
    comps = netlist.get("components") or {}
    pin_net: dict[str, dict[str, str]] = {}
    by_net: dict[str, list[NetPin]] = {}
    for _gge, comp in comps.items():
        props = comp.get("props") or {}
        des = str(props.get("Designator") or "")
        pin_map = comp.get("pinInfoMap") or {}
        pin_net[des] = {}
        for pn, info in pin_map.items():
            net = info.get("net")
            if net is None or str(net) == "":
                continue
            net = str(net)
            pin_net[des][str(pn)] = net
            by_net.setdefault(net, []).append(NetPin(des, str(pn)))
    nets = [Net(name=name, pins=pins) for name, pins in by_net.items()]
    return nets, pin_net


def read_board_online(client: Any, session: str, *, project_id: str, schematic: str,
                      page: str, page_uuid: str, page_w: float, page_h: float,
                      board_name: str = "") -> Board:
    """从存活 CLI 会话回读并组装 Board。"""
    args = {"projectId": project_id, "schematic": schematic, "page": page,
            "pageUuid": page_uuid}

    comps_resp = client.invoke_js(session, JS_READ_COMPONENTS, args=args, timeout=180)
    if not comps_resp or comps_resp.get("ok") is False:
        raise ParseFailure("器件回读失败: %s" % (comps_resp or {}).get("error"))
    raw_comps = comps_resp.get("components") or {}

    nl_resp = client.invoke_js(session, JS_READ_NETLIST, args=args, timeout=180)
    if not nl_resp or nl_resp.get("ok") is False:
        raise ParseFailure("网表回读失败: %s" % (nl_resp or {}).get("error"))
    nets, pin_net = _netlist_to_nets(nl_resp.get("netlist"))

    wires: list[Wire] = []
    wire_note: Optional[str] = None
    wr_resp = client.invoke_js(session, JS_READ_WIRES, args=args, timeout=180)
    if wr_resp and wr_resp.get("ok") is not False:
        for w in wr_resp.get("wires") or []:
            wires.append(Wire(kind="online", owner=w.get("net") or "",
                              label=w.get("net"), line=[]))
    else:
        wire_note = "线体几何在线回读未取到（导线仅记网络名）"

    components: list[Component] = []
    for _pid, rc in raw_comps.items():
        ref = rc.get("designator") or ""
        if not ref:
            continue
        pins: dict[str, Pin] = {}
        for num, p in (rc.get("pins") or {}).items():
            pins[str(num)] = Pin(
                num=str(num), name=str(p.get("name") or num),
                side=str(p.get("side") or ""),
                x=float(p.get("x") or 0), y=float(p.get("y") or 0),
                pin_id=str(p.get("pinId") or ""),
            )
        props = rc.get("props") or {}
        components.append(Component(
            ref=ref, device_name=str(rc.get("deviceName") or ""),
            x=float(rc.get("x") or 0), y=float(rc.get("y") or 0),
            rotation=int(rc.get("rotation") or 0), mirror=bool(rc.get("mirror")),
            pins=pins, primitive_id=_pid,
            library_uuid=str(props.get("libraryUuid") or ""),
            lcsc=str(rc.get("lcsc") or ""),
        ))

    if not components:
        raise ParseFailure("在线回读未取到任何器件")

    verify: dict[str, Any] = {"source": "online", "net_count": len(nets),
                              "component_count": len(components)}
    if wire_note:
        verify["note"] = wire_note

    return Board(
        name=board_name or schematic, schematic=schematic, page=page,
        page_uuid=page_uuid, page_w=page_w, page_h=page_h,
        components=components, nets=nets, wires=wires, verify=verify,
    )
