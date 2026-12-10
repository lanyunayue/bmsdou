# -*- coding: utf-8 -*-
"""风险版 / 整改版 ground-truth 自洽性校验。

用法：
  python check_pair.py [--boards <dir>]

校验项：
  1. 风险版 risks 与整改版 fixes 的 id 一一对应，module / severity 一致
  2. 五大规则模块在两块板上各自覆盖 >= 3 类埋点
  3. 每条埋点的 location 坐标全部解析成功，且落在各自图页范围内
  4. 埋点引用的器件 ref 在对应板的 components 中存在
  5. 整改版不得残留 risks；两块板 netlist_ok 且 DRC 为空
  6. anchor 中记录的 SHA256 与磁盘文件一致
"""
import argparse
import hashlib
import io
import json
import os
import sys

MODULES = ("BOM", "拓扑", "高压", "布局", "低功耗")


def load(path):
    with io.open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def module_bucket(name):
    for m in MODULES:
        if m in name:
            return m
    return name


def check(boards_dir):
    problems = []
    notes = []

    risk_dir = os.path.join(boards_dir, "bms-risk-board")
    fix_dir = os.path.join(boards_dir, "bms-fixed-board")
    risk = load(os.path.join(risk_dir, "ground-truth-manifest.json"))
    fix = load(os.path.join(fix_dir, "ground-truth-manifest.json"))

    risks = {r["id"]: r for r in risk.get("risks") or []}
    fixes = {f["id"]: f for f in fix.get("fixes") or []}

    only_risk = sorted(set(risks) - set(fixes))
    only_fix = sorted(set(fixes) - set(risks))
    if only_risk:
        problems.append("risk ids without a fix: %s" % only_risk)
    if only_fix:
        problems.append("fix ids without a risk: %s" % only_fix)

    for rid in sorted(set(risks) & set(fixes)):
        r, f = risks[rid], fixes[rid]
        if r["module"] != f["module"]:
            problems.append("%s module differs: %r vs %r" % (rid, r["module"], f["module"]))
        if r["severity"] != f["severity"]:
            problems.append("%s severity differs: %s vs %s" % (rid, r["severity"], f["severity"]))
        if r.get("type") != f.get("original_type"):
            problems.append("%s risk type != fix original_type" % rid)

    if fix.get("risks"):
        problems.append("fixed board still declares %d risks" % len(fix["risks"]))
    if len(risks) < 20:
        problems.append("risk board has only %d risks, need >= 20" % len(risks))

    for label, man, board_dir in (("risk", risk, risk_dir), ("fixed", fix, fix_dir)):
        comps = man.get("components") or {}
        if isinstance(comps, list):
            comps = {c["ref"]: c for c in comps}
        w = float(man["page_size"]["width"])
        h = float(man["page_size"]["height"])
        for key in ("risks", "fixes"):
            for rec in man.get(key) or []:
                loc = rec.get("location") or []
                if not loc:
                    problems.append("%s %s.%s has no location" % (label, key, rec["id"]))
                for p in loc:
                    if p.get("x") is None or p.get("y") is None:
                        problems.append("%s %s.%s pin %s.%s unresolved"
                                        % (label, key, rec["id"], p.get("ref"), p.get("pin")))
                    elif not (0 <= p["x"] <= w and 0 <= p["y"] <= h):
                        problems.append("%s %s.%s pin %s.%s outside page (%s,%s)"
                                        % (label, key, rec["id"], p.get("ref"), p.get("pin"),
                                           p["x"], p["y"]))
                    if p.get("ref") not in comps:
                        problems.append("%s %s.%s references unknown ref %s"
                                        % (label, key, rec["id"], p.get("ref")))
        v = man.get("verify") or {}
        if not v.get("netlist_ok"):
            problems.append("%s board netlist_ok is false" % label)
        if v.get("drc"):
            problems.append("%s board has %d DRC violations" % (label, len(v["drc"])))
        if v.get("problems"):
            problems.append("%s board has %d verify problems" % (label, len(v["problems"])))
        for name, a in (man.get("anchor") or {}).items():
            path = a["file"]
            if not os.path.isfile(path):
                problems.append("%s anchor %s missing file %s" % (label, name, path))
                continue
            with open(path, "rb") as fh:
                raw = fh.read()
            # 锚点为文本工程文件，哈希按 LF 归一化摘要，兼容工作区 CRLF 与
            # EDA 回写后的换行差异；二进制锚点不能走此归一化。
            digest = hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
            if digest != a["sha256"]:
                problems.append("%s anchor %s sha256 mismatch" % (label, name))
        notes.append("%-6s comps=%d nets=%d wires=%d nc=%d risks=%d fixes=%d page=%sx%s"
                     % (label, len(comps), len(man["nets"]), len(man["wires"]),
                        len(man["no_connect"]), len(man.get("risks") or []),
                        len(man.get("fixes") or []), w, h))

    for label, recs in (("risk", risk.get("risks") or []), ("fixed", fix.get("fixes") or [])):
        buckets = {}
        for rec in recs:
            buckets.setdefault(module_bucket(rec["module"]), set()).add(rec["id"])
        for m in MODULES:
            n = len(buckets.get(m, ()))
            if n < 3:
                problems.append("%s board module %s covers only %d records, need >= 3" % (label, m, n))
        notes.append("%-6s modules: %s" % (label, ", ".join(
            "%s=%d" % (m, len(buckets.get(m, ()))) for m in MODULES)))

    for n in notes:
        print("[info] %s" % n)
    if problems:
        print("[FAIL] %d problem(s):" % len(problems))
        for p in problems:
            print("   - %s" % p)
        return 1
    print("[OK] risk/fixed ground truth is self-consistent: %d paired records" % len(risks))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--boards", default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "..", "boards"))
    args = ap.parse_args()
    return check(os.path.abspath(args.boards))


if __name__ == "__main__":
    sys.exit(main())
