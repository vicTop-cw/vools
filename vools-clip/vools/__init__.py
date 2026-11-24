# -*- coding: utf-8 -*-
"""namespace shim：让独立包 vools-clip 与核心包 vools 共存（开发态 -e / 解压式均适用）。"""
from pkgutil import extend_path

__path__ = extend_path(__path__, __name__)
