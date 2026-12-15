# -*- coding: utf-8 -*-
"""多模型实测矩阵（用户侧运行：配好 API Key 后一键出结果）。

本脚本只读规则引擎已判定的结论喂给模型做机理解释，不伪造任何结论或通过记录。
未配置 Key 的厂商如实标 SKIP。输出 docs/multi-model.md 的实测段。

用法：
  set DEEPSEEK_API_KEY=sk-xxx        # PowerShell: $env:DEEPSEEK_API_KEY="sk-xxx"
  set DASHSCOPE_API_KEY=sk-xxx
  ...（至少配一家）
  python tools/probe_models.py --out docs/multi-model.md

注意：Key 只从环境变量读，绝不写进仓库；.gitignore 已忽略 .env/*.key。
"""
from __future__ import annotations

import argparse
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_SRC = os.path.join(_ROOT, "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from bmsdou.agent.llm import (  # noqa: E402
    PROVIDERS, has_credentials, probe_matrix,
)
from bmsdou.agent.review import build_review  # noqa: E402
from bmsdou.parser.manifest import parse_manifest  # noqa: E402

BOARD = os.path.join(_ROOT, "boards", "bms-risk-board", "ground-truth-manifest.json")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="", help="把实测矩阵追加/写入该文件")
    args = ap.parse_args(argv)

    result = build_review(parse_manifest(BOARD))
    # 只取前 5 条结论作为同套样例，控制 token 与耗时。
    findings = [item.finding.to_dict() for item in result.located[:5]]
    configured = [p for p in PROVIDERS if has_credentials(p)]
    print("已配置 Key 的厂商：%s" % ("/".join(configured) or "（无，全部 SKIP）"))

    results = probe_matrix(findings)
    lines = [
        "## 实测矩阵（自动生成 · %s）" % time.strftime("%Y-%m-%d %H:%M"),
        "",
        "| 厂商 | 模型 | 状态 | 备注 |",
        "|---|---|---|---|",
    ]
    for r in results:
        status = "通过" if r.ok else "SKIP（未配 Key）" if not has_credentials(r.provider) \
            else "失败"
        note = r.text[:80] if r.ok else r.error[:120]
        lines.append("| %s | %s | %s | %s |" % (r.provider, r.model, status,
                                                 note.replace("|", "/")))
    print("\n".join(lines))
    if args.out:
        path = args.out if os.path.isabs(args.out) else os.path.join(_ROOT, args.out)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("# 多模型实测记录\n\n")
            f.write("> 本文件由 `python tools/probe_models.py --out docs/multi-model.md` 生成。\n")
            f.write("> 未配置 API Key 的厂商如实标 SKIP，不存在伪造的通过记录。\n\n")
            f.write("\n".join(lines) + "\n")
        print("已写出 %s" % path)
    passed = sum(1 for r in results if r.ok)
    # 无 Key 全 SKIP 是预期的降级，不算失败；只有"配了 Key 却调用失败"才报错。
    failed_with_key = [r for r in results
                       if not r.ok and has_credentials(r.provider)]
    if failed_with_key:
        print("警告：以下厂商已配 Key 但调用失败：%s"
              % "/".join(r.provider for r in failed_with_key))
        return 1
    if passed == 0:
        print("提示：尚无厂商实测通过；配好 Key 后重跑本脚本。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
