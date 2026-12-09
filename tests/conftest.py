# -*- coding: utf-8 -*-
"""测试公共路径：把 src/ 加入导入路径，定位仓库根目录。"""
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

BOARDS = os.path.join(REPO_ROOT, "boards")
RISK_DIR = os.path.join(BOARDS, "bms-risk-board")
FIXED_DIR = os.path.join(BOARDS, "bms-fixed-board")
