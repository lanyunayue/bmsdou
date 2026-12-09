# -*- coding: utf-8 -*-
"""板子生成器入口：spec(JSON) -> 原理图 -> 网表/DRC 验证 -> ground-truth manifest。

用法：
  python build.py --spec <spec.json> --project <xxx.eprj3> [--schematic MAIN] [--page P1]
                  [--session <id>] [--manifest <out.json>] [--no-clear] [--dry-run]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from eda_cli import Eda, EdaError          # noqa: E402
from board_builder import (BoardBuilder, BuildError, dump_manifest,  # noqa: E402
                           file_anchor)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--project", required=True, help=".eprj3 文件路径或工程目录")
    ap.add_argument("--schematic", default=None)
    ap.add_argument("--page", default=None)
    ap.add_argument("--session", default=None)
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--no-clear", action="store_true", help="不清空图页现有器件/导线")
    ap.add_argument("--dry-run", action="store_true", help="只算布线，不写盘")
    args = ap.parse_args()

    with open(args.spec, "r", encoding="utf-8") as f:
        spec = json.load(f)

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
        probe, page_name=args.page or spec.get("page"), schematic_name=args.schematic or spec.get("schematic"))
    print("[project] id=%s 原理图=%s 图页=%s uuid=%s 尺寸=%sx%s" % (pid, sch, page, page_uuid, w, h))

    b = BoardBuilder(eda, session, pid, sch, page, page_uuid, page_w=w, page_h=h)

    placed, cleared = b.place(spec, clear=not args.no_clear)
    print("[place] 已放置 %d 个器件，清场=%s" % (len(placed), cleared))
    for ref in sorted(placed):
        info = placed[ref]
        pins = ", ".join("%s@(%s,%s)%s" % (k, v["x"], v["y"], v["side"])
                         for k, v in sorted(info["pins"].items()))
        print("   %-4s %-22s %s" % (ref, info["deviceName"], pins))

    wires, nc, bus_rows = b.route(spec, placed)
    print("[route] 导线 %d 条，no-connect %d 个，总线行=%s" % (len(wires), len(nc), bus_rows))
    for net in spec["nets"]:
        print("   %-12s %-5s %s" % (net["name"], net.get("style", "wire"),
                                    " ".join("%s.%s" % (r, p) for r, p in net["pins"])))

    if args.dry_run:
        print("[dry-run] 布线明细：")
        for w_ in wires:
            print("   %-8s %-12s %s" % (w_["kind"], w_["net"] or "-", w_["line"]))
        return 0

    result = b.write(wires, nc)
    print("[write] 导线 %d 条写入，no-connect %d 个，persist=%s" % (
        len(result.get("wires") or []), len(result.get("nc") or []), result.get("persist")))

    problems, actual, drc = b.verify(spec, result)
    root = os.path.dirname(project)
    anchor = {
        "page_file": file_anchor(os.path.join(root, "sch", sch, page + ".esch2")),
        "project_file": file_anchor(project),
    }
    manifest = b.manifest(spec, placed, wires, nc, bus_rows, result, problems, drc,
                          anchor=anchor)
    out = args.manifest or os.path.join(root, "ground-truth-manifest.json")
    dump_manifest(out, manifest)
    print("[manifest] %s" % out)
    print("[anchor] %s sha256=%s" % (anchor["page_file"]["file"],
                                     anchor["page_file"].get("sha256", "-")[:16]))

    print("[netlist] 实际网络：")
    for net in sorted(actual, key=lambda x: (x is None, x)):
        print("   %-14s %s" % (net, " ".join("%s.%s" % p for p in sorted(actual[net]))))

    if problems:
        print("[FAIL] %d 个问题：" % len(problems))
        for p in problems:
            print("   - %s" % p)
        return 1
    print("[OK] 网表与 spec 完全一致，DRC 无违规")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (BuildError, EdaError) as e:
        print("[ERROR] %s" % e)
        sys.exit(2)
