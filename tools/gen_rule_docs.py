# -*- coding: utf-8 -*-
"""从规则 descriptor 生成权威规则清单（防"改了规则忘了改文档"漂移）。

输出 `docs/RULE_INDEX.md`：27 条规则的 id / 模块 / 等级 / 安全关键 / 可自动整改 /
机理文档路径，全部来自 `all_descriptors()`，是单一事实源。人手写 docs/rules/
五份机理文档，工具生成这份索引与一致性校验（tests/test_rule_docs.py）兜底。

用法：python tools/gen_rule_docs.py            # 生成到 docs/RULE_INDEX.md
      python tools/gen_rule_docs.py --check    # 只校验是否已最新，不改文件
"""
from __future__ import annotations

import os
import sys

# 允许从仓库根直接运行：把 src 加进导入路径。
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_SRC = os.path.join(_ROOT, "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from bmsdou.rules.modules import all_descriptors  # noqa: E402
from bmsdou.rules.registry import RuleDescriptor  # noqa: E402

OUT = os.path.join(_ROOT, "docs", "RULE_INDEX.md")
MODULE_NAMES = {
    "hv_isolation": "高压隔离", "bom_margin": "BOM 裕量",
    "topology": "拓扑网表", "layout_si": "布局 SI", "low_power": "低功耗通路",
}
MODULE_ORDER = ["hv_isolation", "bom_margin", "topology", "layout_si", "low_power"]


def generate_index(descriptors: list[RuleDescriptor]) -> str:
    lines = [
        "# Bmsdou 规则清单（自动生成 · 请勿手改）",
        "",
        "> 本表由 `python tools/gen_rule_docs.py` 从规则 descriptor 生成，是规则属性的单一事实源。",
        "> 机理说明见 `docs/rules/` 五份文档；改规则后重跑生成器并提交，一致性由 `tests/test_rule_docs.py` 守护。",
        "",
        "- 规则总数：**%d** 条" % len(descriptors),
        "",
    ]
    for module in MODULE_ORDER:
        items = sorted((d for d in descriptors if d.spec.module == module),
                       key=lambda d: d.spec.rule_id)
        if not items:
            continue
        lines += ["## %s（`%s`）" % (MODULE_NAMES.get(module, module), module), "",
                  "| 规则 ID | 等级 | 安全关键 | 可自动整改 | 机理文档 |",
                  "|---|---|---|---|---|"]
        for d in items:
            spec = d.spec
            lines.append("| `%s` | %s | %s | %s | [%s](%s) |" % (
                spec.rule_id, spec.severity,
                "是" if spec.safety_critical else "否",
                "是" if spec.auto_fix else "否",
                os.path.basename(d.doc) if d.doc else "（缺）",
                d.doc))
        lines.append("")
    lines += [
        "## 一致性契约",
        "",
        "1. 每条规则必须有 `doc` 路径，且文件存在；",
        "2. 五份机理文档「规则清单」表里的规则 ID 必须与本表逐条相等（无孤规则、无漏登记）；",
        "3. 校验命令：`python -m unittest tests.test_rule_docs`。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    content = generate_index(all_descriptors())
    check_only = "--check" in argv
    if check_only:
        if not os.path.isfile(OUT):
            print("规则索引不存在：%s（请运行生成器）" % OUT)
            return 1
        with open(OUT, "r", encoding="utf-8") as f:
            if f.read() != content:
                print("规则索引已过期：%s（请重跑生成器）" % OUT)
                return 1
        print("规则索引已是最新：%s" % OUT)
        return 0
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    print("已生成 %s（%d 条规则）" % (OUT, len(all_descriptors())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
