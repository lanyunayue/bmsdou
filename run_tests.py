# -*- coding: utf-8 -*-
"""阶段 2 解析层一键测试入口。

用法：
    python run_tests.py

零第三方依赖：标准库 unittest，src/ 与 tests/ 自动加入路径。
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

if __name__ == "__main__":
    loader = unittest.TestLoader()
    suite = loader.discover(ROOT, pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
