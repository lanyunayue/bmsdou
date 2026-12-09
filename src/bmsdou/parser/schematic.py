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

from typing import Any, Optional

from ..errors import ParseFailure
from ..models import Board, Component, Net, NetPin, Pin, Point, Wire

JS_READ_COMPONENTS = """
const A = __CLI__.args;
const ID = {projectId: A.projectId, schematicName: A.schematic, pageName: A.page};
const out = {ok: true, components: {}};
try {
  const tab = await eda.dmt_EditorControl.openDocument(A.pageUuid);
  if (!tab) throw new Error('openDocument 失败');
  await eda.dmt_EditorControl.waitForDocumentReady(tab);
  await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 60000});
  const comps = await eda.sch_PrimitiveComponent.getAll('part');
  for (const c of comps) {
    const pid = c.getState_PrimitiveId();
    const g = await eda.sch_SourcePrimitiveComponent.get(
      Object.assign({}, ID, {primitiveId: pid}));
    const props = (g && g.value && g.value.properties) || {};
    const geo = await eda.sch_SourcePin.getGeometry(Object.assign({}, ID, {primitiveId: pid}));
    const pins = {};
    for (const p of ((geo && geo.value) || [])) {
      pins[String(p.pinNumber)] = {
        pinId: p.pinId, x: p.x, y: p.y, side: p.side, name: p.pinName
      };
    }
    out.components[pid] = {
      designator: props.Designator || props.designator || "",
      deviceName: props.DeviceName || props["Device Name"] || "",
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
  const tab = await eda.dmt_EditorControl.openDocument(A.pageUuid);
  if (!tab) throw new Error('openDocument 失败');
  await eda.dmt_EditorControl.waitForDocumentReady(tab);
  await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 60000});
  const ws = await eda.sch_PrimitiveWire.getAll();
  for (const w of ws) {
    out.wires.push({net: w.getState_Net(), id: w.getState_PrimitiveId()});
  }
} catch (e) { out.ok = false; out.error = String(e && e.message || e); }
return out;
"""


def _netlist_to_nets(netlist: Any) -> tuple[list[Net], dict[str, dict[str, str]]]:
    """网表 JSON -> Net 列表 + {designator: {pin: net}} 映射。"""
    if not isinstance(netlist, dict):
        raise ParseFailure("网表不是对象: %r" % type(netlist).__name__)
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
            if net is None:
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
    args = {"projectId": project_id, "schematic": schematic, "page": page}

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
            x=0, y=0, pins=pins,
            primitive_id=_pid,
            library_uuid=str(props.get("libraryUuid") or ""),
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
