# -*- coding: utf-8 -*-
"""重新生成双板报告快照。

只在**确认**结论变化是预期之内时才跑这条命令，并在 commit message 里写明原因。
测试里出现快照差异默认是失败信号，不是提示。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from bmsdou.report.snapshot import normalize, save            # noqa: E402
from bmsdou.agent.review import review_manifest              # noqa: E402

BOARDS = {
    "bms-risk-board": "boards/bms-risk-board/ground-truth-manifest.json",
    "bms-fixed-board": "boards/bms-fixed-board/ground-truth-manifest.json",
}


def main() -> int:
    outdir = os.path.join(ROOT, "tests", "snapshots")
    for name, rel in BOARDS.items():
        result = review_manifest(os.path.join(ROOT, rel),
                                 command="python -m bmsdou review %s" % rel)
        path = os.path.join(outdir, name + ".json")
        save(path, normalize(result.to_dict()))
        s = result.summary()
        print("%-16s 结论 %2d 条（高 %d / 中 %d / 低 %d）→ %s"
              % (name, s["total"], s["high"], s["medium"], s["low"],
                 os.path.relpath(path, ROOT).replace("\\", "/")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
