# -*- coding: utf-8 -*-
"""规则文档一致性校验（工程严谨性 · 防"改规则忘改文档"漂移）。

守护三件事：
  1. 27 条规则都有非空的机理文档路径，且文件真实存在；
  2. 五份 docs/rules/*.md「规则清单」表里的规则 ID 与 descriptor 逐条相等；
  3. 自动生成的 docs/RULE_INDEX.md 与当前 descriptor 一致（未过期）。
"""
import os
import re
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_SRC = os.path.join(_ROOT, "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from bmsdou.rules.modules import all_descriptors  # noqa: E402

GEN = os.path.join(_ROOT, "tools", "gen_rule_docs.py")


def _doc_ids(path: str) -> set[str]:
    """从机理文档的 Markdown 表格里抽取反引号包裹的规则 ID。"""
    ids: set[str] = set()
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            m = re.match(r"\|\s*`([a-z_]+\.[a-z0-9_]+)`\s*\|", line)
            if m:
                ids.add(m.group(1))
    return ids


class RuleDocsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.descs = all_descriptors()

    def test_all_rules_have_doc_path(self):
        missing = [d.spec.rule_id for d in self.descs if not d.doc]
        self.assertEqual(missing, [], "以下规则缺机理文档路径：%s" % missing)

    def test_doc_files_exist(self):
        absent = []
        for d in self.descs:
            full = os.path.join(_ROOT, d.doc.replace("/", os.sep))
            if not os.path.isfile(full):
                absent.append((d.spec.rule_id, d.doc))
        self.assertEqual(absent, [], "机理文档文件不存在：%s" % absent)

    def test_doc_tables_match_descriptors(self):
        """每份机理文档的规则表必须与该模块的 descriptor 规则集合逐条相等。"""
        by_module: dict[str, set[str]] = {}
        for d in self.descs:
            by_module.setdefault(d.spec.module, set()).add(d.spec.rule_id)
        doc_to_module = {
            "BOM裕量.md": "bom_margin", "高压隔离.md": "hv_isolation",
            "拓扑网表.md": "topology", "布局SI.md": "layout_si",
            "低功耗通路.md": "low_power",
        }
        for name, module in doc_to_module.items():
            path = os.path.join(_ROOT, "docs", "rules", name)
            doc_ids = _doc_ids(path)
            expected = by_module.get(module, set())
            self.assertEqual(doc_ids, expected,
                             "%s 规则表与 descriptor 不一致：缺 %s / 多 %s"
                             % (name, sorted(expected - doc_ids),
                                sorted(doc_ids - expected)))

    def test_index_up_to_date(self):
        """自动生成的 RULE_INDEX.md 必须与当前 descriptor 一致。"""
        sys.path.insert(0, os.path.dirname(GEN))
        import gen_rule_docs
        expected = gen_rule_docs.generate_index(self.descs)
        index_path = os.path.join(_ROOT, "docs", "RULE_INDEX.md")
        self.assertTrue(os.path.isfile(index_path), "规则索引未生成")
        with open(index_path, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), expected, "规则索引已过期，请重跑生成器")

    def test_rule_count(self):
        self.assertEqual(len(self.descs), 27)


if __name__ == "__main__":
    unittest.main()
