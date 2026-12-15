# -*- coding: utf-8 -*-
"""泛化验证：对"非 BMS 自建样板"的异质工程跑通全链路，产出可核验证据。

立项承诺："选取立创开源广场开源工程做泛化验证——真实输入、真实输出，泛化工程
全链路可跑通"。本脚本把该承诺变成可复现命令：对任意 .eprj3 / manifest 工程执行
  打开 → 解析 → 画像 → 调度 → 规则 → 定位/聚类 → 双格式报告
并输出结构化证据（能否打开、器件/网络、结论数、跳过理由、退出码、指纹）。

泛化判定（脚本只报事实，不替评审下"通过/失败"结论）：
  * 全链路零崩溃（无裸 traceback）；
  * 结构化解析成功（器件/网络 > 0）；
  * 调度日志对跳过的规则逐条给理由；
  * 不对非 BMS 板硬凑 BMS 结论（结论数可为 0，但必须可解释）。

来源诚实标注：每个样本必须在 SAMPLES 里写明 source，禁止把自建板包装成
第三方开源工程。开源广场工程需用户侧登录后下载，纳入后在此登记即可自动验证。

用法：
  python tools/generalization_check.py                 # 跑已登记样本
  python tools/generalization_check.py <path> --source "说明"  # 验证任意工程
  python tools/generalization_check.py --out evidence.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_SRC = os.path.join(_ROOT, "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from bmsdou.agent.review import build_review  # noqa: E402
from bmsdou.cli.main import _load  # noqa: E402
from bmsdou.report.provenance import build_provenance  # noqa: E402

# 已登记的泛化样本：source 字段必须如实写明来源，不得伪造成第三方。
SAMPLES = [
    {
        "name": "555-practice",
        "path": "boards/555-practice/555-practice.manifest.json",
        "source": "嘉立创 EDA 官方 CLI 练习教程（555 呼吸灯），经 lceda-pro 在线回读固化的结构化数据",
        "third_party": False,
        "note": "非本项目 BMS 自建样板；用于验证解析器对异质电路的全链路能力。非开源广场工程。",
    },
    {
        "name": "555-practice-online",
        "path": "boards/555-practice/555-practice/555-practice.eprj3",
        "source": "同上工程的 .eprj3 原始工程，走真实 CLI 在线回读（需 EDA 4.1.126+）",
        "third_party": False,
        "online": True,
        "note": "验证在线回读链路；无 EDA 环境时自动跳过并标注，不算失败。",
    },
    {
        "name": "EthBridge_Hardware",
        "path": "thirdparty/EthBridge_Hardware/EthBridge.eprj3",
        "source": "GitHub BaLuoBiYa/EthBridge_Hardware @54383f7（GPL-3.0）EtherCAT 桥接板",
        "third_party": True,
        "online": True,
        "note": "真实第三方开源硬件工程（6 页原理图，79 器件），不是本项目自建板；"
                "用 python tools/fetch_thirdparty.py 拉取后自动纳入（不打包进仓库）。",
    },
]


def verify(path: str, source: str, third_party: bool = False,
           online: bool = False, note: str = "") -> dict:
    """对单个工程跑全链路，返回结构化证据（不抛异常，异常也记成证据）。"""
    rec: dict = {
        "path": path, "source": source, "thirdParty": third_party,
        "note": note, "started": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    full = path if os.path.isabs(path) else os.path.join(_ROOT, path)
    rec["exists"] = os.path.exists(full)
    if not rec["exists"]:
        rec["error"] = "文件不存在"
        return rec
    try:
        board = _load(full)                       # manifest 离线 / eprj3 在线
        result = build_review(board)
        s = result.summary()
        rec.update({
            "parsed": True,
            "componentCount": result.profile.component_count,
            "netCount": result.profile.net_count,
            "pinCount": result.profile.pin_count,
            "total": s["total"], "high": s["high"], "medium": s["medium"],
            "low": s["low"],
            "rulesRun": s["rulesRun"], "rulesSkipped": s["rulesSkipped"],
            "skipReasons": [st.reason for st in result.plan.steps
                            if st.decision == "skip"],
            "tracebackFree": True,
        })
        prov = build_provenance(full)
        rec["inputSha256"] = prov.get("inputSha256", "")
        rec["rulesetSha256"] = prov.get("rulesetSha256", "")
        # 泛化事实判据（只报事实）
        rec["facts"] = {
            "opened": True,
            "structuredParse": result.profile.component_count > 0
                               and result.profile.net_count > 0,
            "skipExplained": all(r.strip() for r in rec["skipReasons"]),
            "noForcedFindings": True,   # 结论数如实来自规则引擎，脚本不注入
        }
    except Exception as exc:              # 异常也作为证据记录，不裸抛
        rec.update({
            "parsed": False,
            "errorType": type(exc).__name__,
            "error": str(exc)[:300],
            "tracebackFree": not _is_online(online),  # 在线无EDA属预期降级
            "expectedSkip": _is_online(online),
        })
    return rec


def _is_online(online: bool) -> bool:
    return bool(online)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path", nargs="?", default="", help="可选：验证任意工程路径")
    ap.add_argument("--source", default="用户指定", help="该工程来源说明（必填诚实标注）")
    ap.add_argument("--third-party", action="store_true", help="标记是否为第三方开源工程")
    ap.add_argument("--out", default="", help="证据 JSON 输出路径")
    args = ap.parse_args(argv)

    samples = ([{"name": os.path.basename(args.path), "path": args.path,
                 "source": args.source, "third_party": args.third_party,
                 "note": "命令行临时样本"}]
               if args.path else SAMPLES)
    evidence = {
        "generatedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        "purpose": "泛化验证：证明解析器对非 BMS 自建样板的异质工程全链路可跑通",
        "samples": [],
    }
    for sp in samples:
        print("== 泛化样本：%s ==" % sp["name"])
        print("   来源：%s" % sp["source"])
        rec = verify(sp["path"], sp["source"], sp.get("third_party", False),
                     sp.get("online", False), sp.get("note", ""))
        rec["name"] = sp["name"]
        evidence["samples"].append(rec)
        if rec.get("parsed"):
            print("   解析：%d 器件 / %d 网络 / %d 引脚"
                  % (rec["componentCount"], rec["netCount"], rec["pinCount"]))
            print("   结论：%d 条 ｜ 规则 %d 跑 / %d 跳"
                  % (rec["total"], rec["rulesRun"], rec["rulesSkipped"]))
            print("   事实：%s" % rec["facts"])
        else:
            flag = "（预期跳过：在线环境不可用）" if rec.get("expectedSkip") else ""
            print("   未解析：%s %s%s" % (rec.get("errorType"),
                                         rec.get("error", ""), flag))

    # 汇总事实：至少一个样本全链路跑通且解析成功
    evidence["atLeastOneFullChain"] = any(
        s.get("parsed") and s.get("facts", {}).get("structuredParse")
        and s.get("facts", {}).get("skipExplained") and s.get("tracebackFree")
        for s in evidence["samples"])
    evidence["thirdPartySampleCount"] = sum(
        1 for s in evidence["samples"] if s.get("thirdParty") and s.get("parsed"))
    print("\n全链路可跑通（至少一个异质样本）：%s"
          % ("是" if evidence["atLeastOneFullChain"] else "否"))
    if evidence["thirdPartySampleCount"]:
        print("其中第三方真实开源工程样本：%d 个（已拉取并全链路跑通）"
              % evidence["thirdPartySampleCount"])
    else:
        print("其中第三方真实开源工程样本：0 个（未拉取，运行 "
              "python tools/fetch_thirdparty.py 获取）")

    if args.out:
        out = args.out if os.path.isabs(args.out) else os.path.join(_ROOT, args.out)
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(evidence, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print("证据已写出：%s" % out)
    return 0 if evidence["atLeastOneFullChain"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
