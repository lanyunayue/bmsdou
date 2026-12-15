# -*- coding: utf-8 -*-
"""Bmsdou 项目包。

模块划分：
  * errors   异常分类体系
  * models   结构化数据模型（schema）
  * cli      lceda-pro CLI 封装（握手 / 超时 / 降级）
  * parser   离线工程索引、manifest 基线、在线回读解析
  * rules    规则引擎：证据模型 / 注册表 / 优先级链 / 五大模块 / selftest
  * eco      纯文件级 ECO：记录流改写器件属性 → 官方格式复验（闭环改版）
"""
__version__ = "0.6.0"
