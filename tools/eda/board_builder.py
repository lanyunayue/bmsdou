# -*- coding: utf-8 -*-
"""声明式板子生成器：spec -> 原理图（器件 / 导线 / No-Connect）-> 网表 + DRC 验证 -> ground-truth manifest。

布线模型（v2，全部引脚必须为 left/right 朝向）：
  * 电源 / 地网（style=stub）：每个引脚向外引一条具名短桩（wire + net），靠网络名连通；
  * 信号网（style=wire）：每个引脚沿所在边水平逃逸到「本器件簇本侧唯一列」，
    再竖直上行到该网络唯一总线行。
  * 连通性由「WIRE 组」决定：同网络折线若写成多个 WIRE 组，即使端点重合也不连通
    （TSchLine 官方注释 + 实测确认）。因此信号网一律走画布
    `sch_PrimitiveWire.create()`，它会把首尾相接的导线并入同一个宿主 WIRE 组，
    并返回宿主组 ID；本生成器按「链式顺序」逐段创建（每段端点必落在上一段端点上），
    并断言同一网络所有段返回的组 ID 完全一致 —— ID 一致即连通成立。
  * 画布 create 的两条硬规则已纳入校验：
      - 落点落在既有线段中部会自动打断并生成 junction（故跨网端点不得落在他人线段内部）；
      - 导线交叉默认不连通（故不同网络允许交叉）。
写盘前做几何冲突校验（跨网端点重合 / 端点落入他人线段 / 线段穿过关键点 /
共线重叠 / 列冲突 / 越界 / 漏接引脚）。
"""
import json
import os
import hashlib

from eda_cli import EdaError

GAP = 50          # 引脚 -> 走线列最小间距（避开电源短桩与符号本体）
COL_STEP = 10     # 同器件同侧走线列间距
STUB = 30         # 电源 / 地短桩长度
BUS_Y0 = 740      # 总线行起始 y（页面上方，避开右下标题栏与全部器件）
BUS_STEP = 10     # 总线行间距（必须是 5 的倍数，否则触发 DRC NETOBJECTONGRID）
MARGIN = 20       # 距图框边界的最小留白
CLUSTER_TOL = 30  # 锚点 x 差值在此以内的器件归为同一走线簇
BODY_PAD = 10     # 器件体按引脚外接矩形再外扩的余量（覆盖符号本体与位号/值文字）


class BuildError(RuntimeError):
    pass


JS_PROBE = """
const out = {ok: true};
try {
  out.projectInfo = await eda.dmt_Project.getCurrentProjectInfo();
  out.schematics = await eda.dmt_Schematic.getAllSchematicsInfo();
  out.pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
} catch (e) { out.ok = false; out.error = String(e && e.message || e); }
return out;
"""

JS_PLACE = """
const A = __CLI__.args;
const out = {ok: true, cleared: {}, placed: {}, attrSynced: 0};
const ID = {projectId: A.projectId, schematicName: A.schematic, pageName: A.page};
const RESERVED = ['Symbol', 'SymbolName', 'Device', 'DeviceName', 'Devices',
                  'Footprint', 'FootprintName', 'Footprints', 'Unique ID'];
try {
  if (A.clear) {
    const tab = await eda.dmt_EditorControl.openDocument(A.pageUuid);
    if (!tab) throw new Error('openDocument 失败');
    if (!(await eda.dmt_EditorControl.waitForDocumentReady(tab))) throw new Error('图页未就绪');
    await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 60000});
    const comps = await eda.sch_PrimitiveComponent.getAll('part');
    const wires = await eda.sch_PrimitiveWire.getAll();
    let nc = 0, nw = 0;
    for (const c of comps) {
      const r = await eda.sch_SourcePrimitiveComponent.remove(
        Object.assign({}, ID, {primitiveId: c.getState_PrimitiveId(), withWires: true}));
      if (r && r.ok) nc++;
    }
    await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 60000});
    // 器件带走的导线之外，残留导线用画布 delete 批量清掉
    const rest = await eda.sch_PrimitiveWire.getAll();
    if (rest.length) {
      const ids = rest.map(function (w) { return w.getState_PrimitiveId(); });
      if (await eda.sch_PrimitiveWire.delete(ids)) nw = ids.length;
    }
    out.cleared = {components: nc, wires: nw};
    await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 60000});
    const left = await eda.sch_PrimitiveComponent.getAll('part');
    const leftW = await eda.sch_PrimitiveWire.getAll();
    out.cleared.residual = {components: left.length, wires: leftW.length};
    if (left.length || leftW.length) {
      throw new Error('清场后仍有残留: ' + JSON.stringify(out.cleared.residual));
    }
  }
  for (const c of A.components) {
    const devs = await eda.lib_Device.getByLcscIds([c.lcsc]);
    const d = Array.isArray(devs) ? devs[0] : devs;
    if (!d) throw new Error('库中找不到器件 ' + c.lcsc);
    const r = await eda.sch_SourcePrimitiveComponent.add(Object.assign({}, ID, {
      libraryUuid: d.libraryUuid, name: d.name, x: c.x, y: c.y,
      designator: c.ref, rotation: c.rotation || 0, mirror: !!c.mirror
    }));
    if (!r || !r.ok) throw new Error('放置失败 ' + c.ref + ': ' + JSON.stringify(r && r.error));
    const pid = r.value.primitiveId;
    // 按来源库同步业务属性：工程库副本可能陈旧（例如 Name 应为表达式 ={Value} 却是字面量），
    // 会触发 DRC ATTRMATCHCODE。位号由本生成器掌控，不从库覆盖。
    const libProps = d.otherProperty || {};
    const g0 = await eda.sch_SourcePrimitiveComponent.get(Object.assign({}, ID, {primitiveId: pid}));
    const cur = (g0 && g0.value && g0.value.properties) || {};
    const merged = {};
    for (const k in cur) { if (RESERVED.indexOf(k) < 0) merged[k] = cur[k]; }
    for (const k in libProps) {
      if (RESERVED.indexOf(k) < 0 && k !== 'Designator') merged[k] = libProps[k];
    }
    const u = await eda.sch_SourcePrimitiveComponent.update(
      Object.assign({}, ID, {primitiveId: pid, properties: merged}));
    if (!u || !u.ok) throw new Error('属性同步失败 ' + c.ref + ': ' + JSON.stringify(u && u.error));
    out.attrSynced++;
    const g = await eda.sch_SourcePin.getGeometry(Object.assign({}, ID, {primitiveId: pid}));
    if (!g || !g.ok) throw new Error('引脚几何失败 ' + c.ref + ': ' + JSON.stringify(g && g.error));
    const pins = {};
    for (const p of g.value) {
      pins[String(p.pinNumber)] = {
        pinId: p.pinId, x: p.x, y: p.y, side: p.side, name: p.pinName, length: p.length
      };
    }
    out.placed[c.ref] = {
      primitiveId: pid, designator: r.value.designator,
      deviceName: d.name, libraryUuid: d.libraryUuid, pins: pins
    };
  }
} catch (e) { out.ok = false; out.error = String(e && e.message || e); }
return out;
"""

JS_WRITE = """
const A = __CLI__.args;
const out = {ok: true, wires: [], nc: [], errors: [], groups: {}};
const ID = {projectId: A.projectId, schematicName: A.schematic, pageName: A.page};
try {
  // 画布 create 需要图页已在前端打开
  const tab = await eda.dmt_EditorControl.openDocument(A.pageUuid);
  if (!tab) throw new Error('openDocument 失败');
  if (!(await eda.dmt_EditorControl.waitForDocumentReady(tab))) throw new Error('图页未就绪');
  await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 60000});

  // 阶段 1：电源 / 地短桩走 Source API（写盘路径），靠同名 net 连通
  for (const w of A.wires) {
    if (w.kind !== 'stub') continue;
    const opt = Object.assign({}, ID, {line: w.line});
    if (w.net) opt.net = w.net;
    const r = await eda.sch_SourcePrimitiveWire.add(opt);
    if (!r || !r.ok) { out.errors.push({kind: 'stub', wire: w, error: JSON.stringify(r && r.error)}); continue; }
    out.wires.push({kind: w.kind, owner: w.owner, id: r.value.primitiveId, net: r.value.net});
  }
  // 关键：Source 层写入后必须等文档一致，否则后续画布 create 会全部 "create failed!"（已实测）
  await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 60000});

  // 阶段 2：信号网走画布 create，线段首尾相接即并入宿主 WIRE 组（组一致 = 连通）
  for (const w of A.wires) {
    if (w.kind === 'stub') continue;
    const flat = [];
    for (const p of w.line) { flat.push(p[0], p[1]); }
    let id = null;
    try {
      const prim = await eda.sch_PrimitiveWire.create(flat, w.net ? w.net : null);
      id = prim.getState_PrimitiveId();
    } catch (e) {
      out.errors.push({kind: 'create', wire: w, error: String(e && e.message || e)});
      continue;
    }
    out.wires.push({kind: w.kind, owner: w.owner, id: id, net: w.net || null});
    if (out.groups[w.owner] === undefined) {
      out.groups[w.owner] = id;
    } else if (out.groups[w.owner] !== id) {
      out.errors.push({kind: 'merge', wire: w,
        error: '未并入宿主组（连通性失败）: 宿主=' + out.groups[w.owner] + ' 本段=' + id});
    }
  }
  for (const n of A.nc) {
    const r = await eda.sch_SourcePin.setNoConnect(
      Object.assign({}, ID, {primitiveId: n.primitiveId, pinId: n.pinId, noConnect: true}));
    if (!r || !r.ok) { out.errors.push({kind: 'nc', pin: n, error: JSON.stringify(r && r.error)}); continue; }
    out.nc.push(r.value);
  }
  const p = await eda.sch_SourceDocument.waitForPersistReady({projectId: A.projectId});
  out.persist = (p && p.value) ? p.value : p;
  out.consistent = await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 60000});
  const ws = await eda.sch_PrimitiveWire.getAll();
  out.finalNets = ws.map(function (w) { return w.getState_Net(); });
  out.netlist = (await eda.sch_Netlist.getNetlist()) || '';
  out.drc = await eda.sch_Drc.check(true, false, true);
} catch (e) { out.ok = false; out.error = String(e && e.message || e); }
return out;
"""


def _pt_key(x, y):
    return (int(round(x)), int(round(y)))


class BoardBuilder(object):
    def __init__(self, eda, session, project_id, schematic_name, page_name, page_uuid,
                 page_w=1170, page_h=825):
        self.eda = eda
        self.session = session
        self.project_id = project_id
        self.schematic = schematic_name
        self.page = page_name
        self.page_uuid = page_uuid
        self.page_w = page_w
        self.page_h = page_h

    def _ident(self):
        return {"projectId": self.project_id, "schematic": self.schematic, "page": self.page}

    # ------------------------------------------------------------------ 探测
    @staticmethod
    def probe(eda, session):
        """工程刚打开时 API 可能还没就绪，重试几次再判定失败。"""
        last = None
        for _ in range(5):
            last = eda.invoke_js(session, JS_PROBE)
            if last and last.get("ok") is not False and last.get("projectInfo"):
                return last
            eda.invoke_js(session, "await eda.dmt_Project.waitForReady(undefined, 3000); return true;",
                          timeout=60)
        raise BuildError("probe 失败: %s" % json.dumps(last, ensure_ascii=False)[:400])

    @staticmethod
    def pick_page(probe, page_name=None, schematic_name=None):
        """从 probe 结果里挑图页，返回 (projectId, 原理图名, 图页名, 图页uuid, 宽, 高)。"""
        info = probe.get("projectInfo") or {}
        pid = None
        for k in ("uuid", "projectUuid", "id", "projectId"):
            if isinstance(info, dict) and info.get(k):
                pid = info[k]
                break
        if not pid:
            raise BuildError("拿不到 projectId: %s" % json.dumps(info, ensure_ascii=False)[:400])
        sch_name = {}
        for s in probe.get("schematics") or []:
            sch_name[s.get("uuid")] = s.get("name")
        pages = probe.get("pages") or []
        if not pages:
            raise BuildError("工程内没有原理图图页")
        target = None
        for p in pages:
            if page_name and p.get("name") != page_name:
                continue
            if schematic_name and sch_name.get(p.get("parentSchematicUuid")) != schematic_name:
                continue
            target = p
            break
        if target is None:
            raise BuildError("找不到图页 %s / %s，现有: %s" % (
                schematic_name, page_name,
                [(sch_name.get(p.get("parentSchematicUuid")), p.get("name")) for p in pages]))
        tb = target.get("titleBlockData") or {}
        w = int(float((tb.get("Width") or {}).get("value") or 1170))
        h = int(float((tb.get("Height") or {}).get("value") or 825))
        return pid, sch_name.get(target.get("parentSchematicUuid")), target.get("name"), \
            target.get("uuid"), w, h

    # ------------------------------------------------------------------ 放置
    def place(self, spec, clear=True):
        args = dict(self._ident())
        args["pageUuid"] = self.page_uuid
        args["clear"] = bool(clear)
        args["components"] = spec["components"]
        v = self.eda.invoke_js(self.session, JS_PLACE, args=args, timeout=240)
        if not v or v.get("ok") is False:
            raise BuildError("放置阶段失败: %s" % (v or {}).get("error"))
        return v["placed"], v.get("cleared") or {}

    # ------------------------------------------------------------------ 布线
    def route(self, spec, placed):
        pin_index = {}
        for ref, info in placed.items():
            for num, p in info["pins"].items():
                rec = dict(p)
                rec.update({"ref": ref, "num": str(num), "primitiveId": info["primitiveId"]})
                pin_index[(ref, str(num))] = rec

        used = set()
        for net in spec["nets"]:
            for ref, num in net["pins"]:
                key = (ref, str(num))
                if key not in pin_index:
                    raise BuildError("网络 %s 引用了不存在的引脚 %s" % (net["name"], key))
                if key in used:
                    raise BuildError("引脚 %s 被重复分配" % (key,))
                used.add(key)
        nc = []
        for ref, num in spec.get("no_connect", []):
            key = (ref, str(num))
            if key not in pin_index:
                raise BuildError("no_connect 引用了不存在的引脚 %s" % (key,))
            if key in used:
                raise BuildError("引脚 %s 既接线又标了 no-connect" % (key,))
            used.add(key)
            nc.append({"ref": ref, "num": str(num),
                       "primitiveId": pin_index[key]["primitiveId"],
                       "pinId": pin_index[key]["pinId"]})
        missing = sorted(set(pin_index) - used)
        if missing:
            raise BuildError("以下引脚既未接线也未标 no-connect: %s" % (missing,))

        wires = []
        wire_pins = []
        bus_rows = {}
        idx = 0
        stub_len = self._stub_lengths(spec, pin_index)
        for net in spec["nets"]:
            style = net.get("style", "wire")
            if style == "stub":
                for ref, num in net["pins"]:
                    p = pin_index[(ref, str(num))]
                    dx, dy = self._outward(p["side"], p["ref"], p["num"])
                    n = stub_len.get((ref, str(num)), STUB)
                    wires.append({
                        "kind": "stub", "owner": net["name"], "net": net["name"],
                        "ref": ref, "num": str(num),
                        "line": [[p["x"], p["y"]], [p["x"] + dx * n, p["y"] + dy * n]],
                    })
            else:
                if len(net["pins"]) < 2:
                    raise BuildError("信号网 %s 少于 2 个引脚" % net["name"])
                bus_rows[net["name"]] = BUS_Y0 + BUS_STEP * idx
                idx += 1
                for ref, num in net["pins"]:
                    wire_pins.append((net["name"], pin_index[(ref, str(num))]))
        for netname, p in wire_pins:
            if p["side"] not in ("left", "right"):
                raise BuildError("器件 %s 引脚 %s 朝向 %s，v1 布线只支持 left/right（请旋转器件）"
                                 % (p["ref"], p["num"], p["side"]))

        # 走线列按「器件簇」分配：锚点 x 相近的器件共用左右两侧的列区间，        # 同簇同侧按 y 从高到低排，顶部引脚拿最内列 —— 竖直上行时不会与同侧逃逸线交叉。
        anchor_x = {c["ref"]: c["x"] for c in spec["components"]}
        order = sorted(anchor_x, key=lambda r: anchor_x[r])
        clusters = []
        for ref in order:
            if clusters and abs(anchor_x[ref] - anchor_x[clusters[-1][-1]]) <= CLUSTER_TOL:
                clusters[-1].append(ref)
            else:
                clusters.append([ref])

        col = {}
        for members in clusters:
            pin_xs = [p["x"] for r in members for p in placed[r]["pins"].values()]
            left_x, right_x = min(pin_xs), max(pin_xs)
            for side, base, step in (("right", right_x, 1), ("left", left_x, -1)):
                items = [(netname, p) for netname, p in wire_pins
                         if p["ref"] in members and p["side"] == side]
                if not items:
                    continue
                items.sort(key=lambda t: (-t[1]["y"], t[1]["ref"], t[1]["num"]))
                for rank, (netname, p) in enumerate(items):
                    col[(p["ref"], p["num"])] = base + step * (GAP + COL_STEP * rank)

        for net in spec["nets"]:
            if net.get("style", "wire") == "stub":
                continue
            name = net["name"]
            y = bus_rows[name]
            cols = sorted((col[(ref, str(num))], pin_index[(ref, str(num))])
                          for ref, num in net["pins"])
            n = len(cols)
            if n == 2:
                # 两端网络：一条 U 形折线搞定，无需结点
                (c0, p0), (c1, p1) = cols
                wires.append({"kind": "net", "owner": name, "net": name, "line": [
                    [p0["x"], p0["y"]], [c0, p0["y"]], [c0, y],
                    [c1, y], [c1, p1["y"]], [p1["x"], p1["y"]]]})
                continue
            # 链式顺序：每段新导线的端点必定落在上一段的端点上，
            # 画布 create 会把它并入宿主 WIRE 组（同一组 = 连通）。
            # net 名只标在首段上，后续段传 null 继承宿主组网络名。
            c, p = cols[0]
            wires.append({"kind": "net-first", "owner": name, "net": name,
                          "line": [[p["x"], p["y"]], [c, p["y"]], [c, y], [cols[1][0], y]]})
            for i in range(1, n - 1):
                c, p = cols[i]
                wires.append({"kind": "net-mid", "owner": name, "net": None,
                              "line": [[p["x"], p["y"]], [c, p["y"]], [c, y]]})
                if i < n - 2:
                    wires.append({"kind": "bus", "owner": name, "net": None,
                                  "line": [[c, y], [cols[i + 1][0], y]]})
            c, p = cols[-1]
            wires.append({"kind": "net-last", "owner": name, "net": None,
                          "line": [[p["x"], p["y"]], [c, p["y"]], [c, y], [cols[-2][0], y]]})

        pin_points = {}
        for key, p in pin_index.items():
            pin_points[_pt_key(p["x"], p["y"])] = key
        problems = self._validate(wires, pin_points, pin_index, spec)
        if problems:
            raise BuildError("布线几何校验未通过:\n  - " + "\n  - ".join(problems))
        return wires, nc, bus_rows

    @staticmethod
    def _stub_lengths(spec, pin_index):
        """按「器件 + 引脚侧」分组错开短桩长度，避免密集引脚的网络标签互相压盖。

        spec["stub_levels"] = N 时启用：同侧引脚按 y 从高到低排序，第 rank 个取
        STUB + stub_step * (rank % N)。缺省 N=1 即全部等长（与旧行为一致）。
        """
        levels = int(spec.get("stub_levels", 1) or 1)
        if levels <= 1:
            return {}
        step = int(spec.get("stub_step", 10))
        groups = {}
        for net in spec["nets"]:
            if net.get("style", "wire") != "stub":
                continue
            for ref, num in net["pins"]:
                p = pin_index[(ref, str(num))]
                groups.setdefault((ref, p["side"]), []).append(p)
        out = {}
        for items in groups.values():
            items.sort(key=lambda p: (-p["y"], p["num"]))
            for rank, p in enumerate(items):
                out[(p["ref"], p["num"])] = STUB + step * (rank % levels)
        return out

    @staticmethod
    def _outward(side, ref, num):
        if side == "right":
            return (1, 0)
        if side == "left":
            return (-1, 0)
        if side == "top":
            return (0, 1)
        if side == "bottom":
            return (0, -1)
        raise BuildError("未知引脚朝向 %s (%s.%s)" % (side, ref, num))

    # ------------------------------------------------------------------ 几何校验
    def _validate(self, wires, pin_points, pin_index, spec):
        problems = []
        segs = []
        for wi, w in enumerate(wires):
            pts = w["line"]
            for i in range(len(pts) - 1):
                (x1, y1), (x2, y2) = pts[i], pts[i + 1]
                if _pt_key(x1, y1) == _pt_key(x2, y2):
                    problems.append("零长线段 #%d %s" % (wi, w["line"]))
                    continue
                if x1 != x2 and y1 != y2:
                    problems.append("斜线段 #%d %s" % (wi, w["line"]))
                    continue
                segs.append({"wi": wi, "owner": w["owner"], "kind": w["kind"],
                             "x1": min(x1, x2), "x2": max(x1, x2),
                             "y1": min(y1, y2), "y2": max(y1, y2)})

        endpoints = {}
        for s in segs:
            for pt in ((s["x1"], s["y1"]), (s["x2"], s["y2"])):
                endpoints.setdefault(pt, set()).add(s["owner"])
        for pt, owners in endpoints.items():
            if len(owners) > 1:
                problems.append("跨网端点重合（会短接）%s: %s" % (pt, sorted(owners)))

        critical = set(endpoints.keys()) | set(pin_points.keys())
        for s in segs:
            for pt in critical:
                if pt in ((s["x1"], s["y1"]), (s["x2"], s["y2"])):
                    continue
                if s["x1"] <= pt[0] <= s["x2"] and s["y1"] <= pt[1] <= s["y2"]:
                    problems.append("线段穿过关键点（不连通且会报悬浮点）%s: %s %s" % (
                        pt, s["kind"], s["owner"]))

        # 画布 create 会在落点处自动打断既有线段并生成 junction，
        # 所以跨网端点绝不能落在他人线段内部（会被短接）；同网内部允许（生成 junction）。
        for s in segs:
            for pt in ((s["x1"], s["y1"]), (s["x2"], s["y2"])):
                for t in segs:
                    if t["owner"] == s["owner"]:
                        continue
                    if pt in ((t["x1"], t["y1"]), (t["x2"], t["y2"])):
                        continue
                    if t["x1"] <= pt[0] <= t["x2"] and t["y1"] <= pt[1] <= t["y2"]:
                        problems.append(
                            "跨网端点落在他人线段内部（画布会自动打断并短接）%s: %s -> %s(%s)" % (
                                pt, s["owner"], t["kind"], t["owner"]))

        for i in range(len(segs)):
            for j in range(i + 1, len(segs)):
                a, b = segs[i], segs[j]
                if a["y1"] == a["y2"] and b["y1"] == b["y2"] and a["y1"] == b["y1"]:
                    if min(a["x2"], b["x2"]) - max(a["x1"], b["x1"]) > 0:
                        problems.append("水平共线重叠 %s(%s) / %s(%s)" % (
                            a["kind"], a["owner"], b["kind"], b["owner"]))
                elif a["x1"] == a["x2"] and b["x1"] == b["x2"] and a["x1"] == b["x1"]:
                    if min(a["y2"], b["y2"]) - max(a["y1"], b["y1"]) > 0:
                        problems.append("垂直共线重叠 %s(%s) / %s(%s)" % (
                            a["kind"], a["owner"], b["kind"], b["owner"]))

        vx = {}
        for s in segs:
            if s["x1"] == s["x2"]:
                vx.setdefault(s["x1"], []).append(s)
        for x, items in vx.items():
            if len(items) > 1:
                problems.append("x=%s 上有多条竖线（列冲突）: %s" % (
                    x, [(i["kind"], i["owner"]) for i in items]))

        lo_x, hi_x = MARGIN, self.page_w - MARGIN
        lo_y, hi_y = MARGIN, self.page_h - MARGIN
        for s in segs:
            if s["x1"] < lo_x or s["x2"] > hi_x or s["y1"] < lo_y or s["y2"] > hi_y:
                problems.append("线段越出图框 %s %s" % (s["kind"], s["owner"]))
        for key, p in pin_index.items():
            if not (lo_x <= p["x"] <= hi_x and lo_y <= p["y"] <= hi_y):
                problems.append("引脚越出图框 %s (%s,%s)" % (key, p["x"], p["y"]))

        # 器件体用「引脚外接矩形 + BODY_PAD」近似：符号本体被别的器件压住时
        # 画布不会报错，但网络标签和位号会叠在一起，截图留证不可读。
        boxes = {}
        for key, p in pin_index.items():
            b = boxes.setdefault(key[0], [p["x"], p["x"], p["y"], p["y"]])
            b[0] = min(b[0], p["x"])
            b[1] = max(b[1], p["x"])
            b[2] = min(b[2], p["y"])
            b[3] = max(b[3], p["y"])
        refs = sorted(boxes)
        for i in range(len(refs)):
            for j in range(i + 1, len(refs)):
                a, b = boxes[refs[i]], boxes[refs[j]]
                if (min(a[1], b[1]) + BODY_PAD > max(a[0], b[0]) and
                        min(a[3], b[3]) + BODY_PAD > max(a[2], b[2])):
                    problems.append("器件体重叠 %s%s / %s%s" % (
                        refs[i], a, refs[j], b))
        pin_refs = {}
        for key, p in pin_index.items():
            pin_refs.setdefault(_pt_key(p["x"], p["y"]), set()).add(key[0])
        for wi, w in enumerate(wires):
            pts = w["line"]
            for i in range(len(pts) - 1):
                (x1, y1), (x2, y2) = pts[i], pts[i + 1]
                sx1, sx2 = min(x1, x2), max(x1, x2)
                sy1, sy2 = min(y1, y2), max(y1, y2)
                own = set(pin_refs.get(_pt_key(x1, y1), ())) | \
                    set(pin_refs.get(_pt_key(x2, y2), ()))
                for ref in refs:
                    if ref in own:
                        continue
                    b = boxes[ref]
                    if (sx2 > b[0] - BODY_PAD and sx1 < b[1] + BODY_PAD and
                            sy2 > b[2] - BODY_PAD and sy1 < b[3] + BODY_PAD):
                        problems.append("导线 #%d %s(%s) 穿过器件体 %s" % (
                            wi, w["kind"], w["owner"], ref))

        owner_of_pin = {}
        for net in spec["nets"]:
            for ref, num in net["pins"]:
                owner_of_pin[(ref, str(num))] = net["name"]
        for key, owner in owner_of_pin.items():
            p = pin_index[key]
            pt = _pt_key(p["x"], p["y"])
            if owner not in endpoints.get(pt, set()):
                problems.append("引脚 %s 未成为 %s 的线段端点" % (key, owner))
        return problems

    # ------------------------------------------------------------------ 写盘 + 验证
    def write(self, wires, nc):
        args = dict(self._ident())
        args["pageUuid"] = self.page_uuid
        args["wires"] = [{"kind": w["kind"], "owner": w["owner"],
                          "line": w["line"], "net": w["net"]} for w in wires]
        args["nc"] = nc
        v = self.eda.invoke_js(self.session, JS_WRITE, args=args, timeout=300)
        if not v or v.get("ok") is False:
            raise BuildError("写盘阶段失败: %s" % (v or {}).get("error"))
        return v

    def verify(self, spec, write_result):
        """比对网表与 spec 期望，返回 (problems, actual, drc)。"""
        nl_text = write_result.get("netlist") or ""
        if not nl_text:
            return ["网表为空（画布可能未就绪）"], {}, write_result.get("drc")
        try:
            nl = json.loads(nl_text)
        except Exception as e:
            return ["网表不是合法 JSON: %s" % e], {}, write_result.get("drc")

        actual = {}
        nc_pins = set((r, n) for r, n in spec.get("no_connect", []))
        nc_seen = {}
        for gge, comp in (nl.get("components") or {}).items():
            des = (comp.get("props") or {}).get("Designator")
            for pn, info in (comp.get("pinInfoMap") or {}).items():
                net = info.get("net")
                key = (des, str(pn))
                if key in nc_pins:
                    nc_seen[key] = net
                    continue
                actual.setdefault(net, set()).add(key)

        problems = []
        expected = {}
        for net in spec["nets"]:
            expected[net["name"]] = set((r, str(n)) for r, n in net["pins"])
        for name, exp in expected.items():
            act = actual.get(name, set())
            if act != exp:
                problems.append("网络 %s 期望 %s，实际 %s" % (
                    name, sorted(exp), sorted(act)))
        for net, pins in actual.items():
            if net not in expected and pins:
                problems.append("出现预期外的网络 %r: %s" % (net, sorted(pins)))
        for key, net in nc_seen.items():
            if net:
                problems.append("no-connect 引脚 %s 却落在网络 %r" % (key, net))
        for key in nc_pins:
            if key not in nc_seen:
                problems.append("no-connect 引脚 %s 未出现在网表" % (key,))

        if write_result.get("errors"):
            for e in write_result["errors"]:
                problems.append("写入失败 %s: %s" % (e.get("kind"), e.get("error")))
        # 信号网连通性硬断言：同一网络的所有线段必须落在同一个 WIRE 组
        groups = write_result.get("groups") or {}
        for net in spec["nets"]:
            if net.get("style", "wire") == "stub":
                continue
            name = net["name"]
            if name not in groups:
                problems.append("网络 %s 没有任何线段写入画布" % name)
            elif not groups[name]:
                problems.append("网络 %s 的宿主组 ID 为空" % name)
        drc = write_result.get("drc")
        if isinstance(drc, list) and drc:
            problems.append("DRC 违规 %d 条: %s" % (
                len(drc), json.dumps(drc, ensure_ascii=False)[:1500]))
        return problems, actual, drc

    # ------------------------------------------------------------------ manifest
    @staticmethod
    def _risk_records(spec, placed, key="risks"):
        """把 spec 里声明的埋点（risks / fixes）展开成带实际坐标的 ground-truth 记录。"""
        out = []
        for r in spec.get(key, []):
            loc = []
            for ref, num in r.get("pins", []):
                info = (placed.get(ref) or {}).get("pins", {}).get(str(num))
                loc.append({"ref": ref, "pin": str(num),
                            "x": (info or {}).get("x"), "y": (info or {}).get("y"),
                            "side": (info or {}).get("side")})
            rec = dict(r)
            rec["location"] = loc
            out.append(rec)
        return out

    def manifest(self, spec, placed, wires, nc, bus_rows, write_result, problems, drc,
                 anchor=None):
        comps = []
        for c in spec["components"]:
            info = placed[c["ref"]]
            comps.append({
                "ref": c["ref"], "lcsc": c["lcsc"], "x": c["x"], "y": c["y"],
                "rotation": c.get("rotation", 0), "mirror": bool(c.get("mirror", False)),
                "primitiveId": info["primitiveId"], "deviceName": info["deviceName"],
                "libraryUuid": info["libraryUuid"],
                "pins": {k: {"x": v["x"], "y": v["y"], "side": v["side"],
                             "name": v["name"], "pinId": v["pinId"]}
                         for k, v in info["pins"].items()},
            })
        return {
            "board": spec.get("name"),
            "generated_by": "bmsdou board_builder",
            "project_id": self.project_id,
            "schematic": self.schematic,
            "page": self.page,
            "page_uuid": self.page_uuid,
            "page_size": {"width": self.page_w, "height": self.page_h, "unit": "10mil"},
            "layout_params": {"gap": GAP, "col_step": COL_STEP, "stub": STUB,
                              "bus_y0": BUS_Y0, "bus_step": BUS_STEP},
            "components": comps,
            "nets": [{"name": n["name"], "style": n.get("style", "wire"),
                      "pins": [[r, str(p)] for r, p in n["pins"]],
                      "bus_y": bus_rows.get(n["name"])} for n in spec["nets"]],
            "wires": [{"kind": w["kind"], "owner": w["owner"], "label": w["net"],
                       "line": w["line"]} for w in wires],
            "no_connect": [[n["ref"], n["num"]] for n in nc],
            "risks": self._risk_records(spec, placed, "risks"),
            "fixes": self._risk_records(spec, placed, "fixes"),
            "verify": {
                "netlist_ok": not problems,
                "problems": problems,
                "drc": drc,
                "wire_ids": [w.get("id") for w in (write_result.get("wires") or [])],
                "wire_groups": write_result.get("groups") or {},
                "final_wire_nets": write_result.get("finalNets") or [],
                "persist": write_result.get("persist"),
                "consistent": write_result.get("consistent"),
            },
            "anchor": anchor or {},
        }


def file_anchor(path):
    """对落盘文件做 SHA256 锚定，用于证明 manifest 与工程文件一一对应。"""
    if not path or not os.path.isfile(path):
        return {"file": (path or "").replace("\\", "/"), "exists": False}
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return {"file": path.replace("\\", "/"), "exists": True,
            "bytes": os.path.getsize(path), "sha256": h.hexdigest()}


def dump_manifest(path, manifest):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    return path
