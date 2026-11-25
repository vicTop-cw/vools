# -*- coding: utf-8 -*-
"""vools.sql_utils：Clip 真源 ``common/sql_utils.py`` 的 core 薄别名。

复用不重写：注释剥离算法实现在 :mod:`vools.data.vtext`
（``VText.discard_comments``，vools/data/vtext.py）。本模块只提供函数级别名
对齐真源 ``discard_comments(s: str) -> str`` 签名，并补齐真源 docstring
明示的「逐行 rstrip」语义（VText 版缺行尾 rstrip，属行为对齐胶水）。
"""
from .data.vtext import VText

__all__ = ["discard_comments"]


def discard_comments(s: str) -> str:
    """去 ``--`` 行注释与 ``/* */`` 块注释；字面量内注释原样保留、逐行 rstrip。"""
    text = str(VText(s or "").discard_comments())
    lines = [line.rstrip() for line in text.split("\n") if line.strip()]
    return "\n".join(lines)
