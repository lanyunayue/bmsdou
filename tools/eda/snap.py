# -*- coding: utf-8 -*-
"""把图页画布渲染区截图存成 PNG（留证用）。

用法：
  python snap.py --project <xxx.eprj3> --out <shot.png> [--session <id>] [--schematic MAIN] [--page P1]
  python snap.py --project <xxx.eprj3> --outdir <dir> --regions 0,600,0,600;600,1200,0,600
      分区放大截图，输出 <dir>/region<N>.png，用于目视检查标签压盖。
"""
import argparse
import base64
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from eda_cli import Eda, EdaError          # noqa: E402
from board_builder import BoardBuilder     # noqa: E402

JS_SNAP = """
const A = __CLI__.args;
const out = {ok: true, b64: null};
try {
  const tab = await eda.dmt_EditorControl.openDocument(A.pageUuid);
  if (!tab) throw new Error('openDocument 失败');
  if (!(await eda.dmt_EditorControl.waitForDocumentReady(tab))) throw new Error('图页未就绪');
  await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 60000});
  await eda.dmt_EditorControl.activateDocument(tab);
  if (A.region) {
    await eda.dmt_EditorControl.zoomToRegion(A.region[0], A.region[1], A.region[2], A.region[3], tab);
  } else {
    await eda.dmt_EditorControl.zoomToAllPrimitives(tab);
  }
  await new Promise(function (r) { setTimeout(r, 2000); });
  const blob = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tab);
  if (!blob) throw new Error('未取到渲染图像');
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let bin = '';
  for (let i = 0; i < bytes.length; i += 0x8000) {
    bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  out.type = blob.type;
  out.b64 = btoa(bin);
} catch (e) { out.ok = false; out.error = String(e && e.message || e); }
return out;
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--out", default=None, help="全页截图输出路径")
    ap.add_argument("--outdir", default=None, help="分区截图输出目录")
    ap.add_argument("--regions", default=None,
                    help="left,right,top,bottom;... 图页坐标 y 轴向上，故 top > bottom")
    ap.add_argument("--session", default=None)
    ap.add_argument("--schematic", default=None)
    ap.add_argument("--page", default=None)
    args = ap.parse_args()

    if not args.out and not (args.outdir and args.regions):
        print("[ERROR] 需要 --out，或同时给 --outdir 与 --regions")
        return 2

    regions = []
    if args.regions:
        regions = [[float(x) for x in reg.split(",")] for reg in args.regions.split(";")]

    eda = Eda()
    project = args.project.replace("\\", "/")
    session = args.session or eda.find_session(project)
    if not session:
        session = eda.open(project)
        print("[session] 新开 %s" % session)
    else:
        print("[session] 复用 %s" % session)

    probe = BoardBuilder.probe(eda, session)
    pid, sch, page, page_uuid, w, h = BoardBuilder.pick_page(
        probe, page_name=args.page, schematic_name=args.schematic)

    def shoot(region):
        v = eda.invoke_js(session, JS_SNAP, args={"pageUuid": page_uuid, "region": region}, timeout=180)
        if not v or v.get("ok") is False:
            raise EdaError("截图失败: %s" % (v or {}).get("error"))
        return v

    def dump(path, v, note):
        d = os.path.dirname(path)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with open(path, "wb") as f:
            f.write(base64.b64decode(v["b64"]))
        print("[snap] %s  %s  page=%s/%s  %s" % (path, v.get("type"), sch, page, note))

    try:
        if args.out:
            dump(os.path.abspath(args.out), shoot(None), "full")
        if regions:
            outdir = os.path.abspath(args.outdir)
            for i, reg in enumerate(regions):
                dump(os.path.join(outdir, "region%d.png" % i), shoot(reg), "region=%s" % reg)
    except EdaError as e:
        print("[ERROR] %s" % e)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except EdaError as e:
        print("[ERROR] %s" % e)
        sys.exit(2)
