# -*- coding: utf-8 -*-
"""五大规则模块聚合。"""
from __future__ import annotations

from . import bom, isolation, layout_si, low_power, topology

ALL_MODULES = (bom, topology, isolation, layout_si, low_power)


def all_descriptors():
    descriptors = []
    for module in ALL_MODULES:
        descriptors.extend(module.descriptors())
    return descriptors
