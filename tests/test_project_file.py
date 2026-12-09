# -*- coding: utf-8 -*-
"""离线工程索引解析单测：正常路径 + 异常三件套（缺失 / 损坏 / 版本不容）。"""
import json
import os
import tempfile
import unittest

from bmsdou.parser.project_file import load_project_index
from bmsdou.errors import ProjectNotFound, ProjectCorrupted, VersionMismatch
from conftest import RISK_DIR, FIXED_DIR


class TestProjectIndex(unittest.TestCase):
    def _eprj3(self, board_dir: str) -> str:
        return os.path.join(board_dir, os.path.basename(board_dir) + ".eprj3")

    def test_risk_board_index(self):
        meta = load_project_index(self._eprj3(RISK_DIR))
        self.assertEqual(meta.name, "bms-risk-board")
        self.assertIn("MAIN", meta.schematic_names())
        self.assertTrue(meta.sheets)
        self.assertTrue(meta.boards)

    def test_fixed_board_index(self):
        meta = load_project_index(self._eprj3(FIXED_DIR))
        self.assertEqual(meta.name, "bms-fixed-board")
        self.assertTrue(meta.schematics)
        self.assertTrue(meta.pcbs)

    def test_not_found(self):
        with self.assertRaises(ProjectNotFound):
            load_project_index(os.path.join(tempfile.gettempdir(), "nope-12345.eprj3"))

    def test_path_is_directory(self):
        with self.assertRaises(ProjectNotFound):
            load_project_index(RISK_DIR)

    def test_corrupted_json(self):
        with tempfile.NamedTemporaryFile("w", suffix=".eprj3", delete=False, encoding="utf-8") as f:
            f.write("{ this is not json ")
            path = f.name
        try:
            with self.assertRaises(ProjectCorrupted):
                load_project_index(path)
        finally:
            os.remove(path)

    def test_missing_profile(self):
        with tempfile.NamedTemporaryFile("w", suffix=".eprj3", delete=False, encoding="utf-8") as f:
            json.dump({"name": "x", "profile": None}, f)
            path = f.name
        try:
            with self.assertRaises(ProjectCorrupted):
                load_project_index(path)
        finally:
            os.remove(path)

    def test_missing_profile_segment(self):
        with tempfile.NamedTemporaryFile("w", suffix=".eprj3", delete=False, encoding="utf-8") as f:
            json.dump({"name": "x", "profile": {"boards": {}}}, f)
            path = f.name
        try:
            with self.assertRaises(ProjectCorrupted):
                load_project_index(path)
        finally:
            os.remove(path)

    def test_version_mismatch(self):
        with tempfile.NamedTemporaryFile("w", suffix=".eprj3", delete=False, encoding="utf-8") as f:
            json.dump({"name": "x", "formatVersion": "5.0.0",
                       "profile": {"boards": {}, "schematics": {}, "sheets": {}}}, f)
            path = f.name
        try:
            with self.assertRaises(VersionMismatch):
                load_project_index(path)
        finally:
            os.remove(path)

    def test_version_compatible(self):
        with tempfile.NamedTemporaryFile("w", suffix=".eprj3", delete=False, encoding="utf-8") as f:
            json.dump({"name": "x", "formatVersion": "4.1.126",
                       "profile": {"boards": {}, "schematics": {}, "sheets": {}}}, f)
            path = f.name
        try:
            meta = load_project_index(path)
            self.assertEqual(meta.name, "x")
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
