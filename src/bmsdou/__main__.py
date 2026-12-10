# -*- coding: utf-8 -*-
"""`python -m bmsdou` 入口。"""
from __future__ import annotations

import sys

from .cli.main import main

if __name__ == "__main__":
    sys.exit(main())
