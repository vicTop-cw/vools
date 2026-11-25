# -*- coding: utf-8 -*-
"""vools.sql_utils 薄别名门禁（clip-api-dispatch 阶段 B-1 / T0.2.1）。

固定输入→期望输出对来自与 Clip 真源 ``common/sql_utils.py`` 的一次性
对照实测（真源只读 import，不在本测试中依赖 D 盘路径）。
签名门禁：参数名/顺序/kind/default 逐项比对（§4.2）。
"""
import inspect
import pytest

from vools import sql_utils

ALIAS = sql_utils.discard_comments

# (输入, Clip 真源期望输出)；None 标记已登记 INTENTIONAL_DIFFS 的字面微差
CASES = [
    ("split(col, '---')[0] as xx_col",
     "split(col, '---')[0] as xx_col"),
    ("select a, b -- trailing comment\nc from t",
     "select a, b\nc from t"),
    ("select 'it''s -- ok' , \"a--b\" from t",
     "select 'it''s -- ok' , \"a--b\" from t"),
    ("select `id--x` from t",
     "select `id--x` from t"),
    ("", ""),
    ("select 1;\n\n\nselect 2;   ",
     "select 1;\nselect 2;"),
    ("select 'back\\slash--x' from t",
     "select 'back\\slash--x' from t"),
]


@pytest.mark.parametrize("src,expected", CASES)
def test_b1_behavior_matches_clip_reference(src, expected):
    """行为等价（§4.2）：与真源对照实测的固定输入→输出逐字一致。"""
    assert ALIAS(src) == expected


def test_b1_block_comment_whitespace_diff_registered():
    """块注释空白宽度差异已登记 INTENTIONAL_DIFFS（SQL 语义等价的字面微差）。"""
    out = ALIAS("select /* block\ncross line */ 1")
    # vools 版 2 空格；真源 3 空格（差异见 tests/clip_parity/INTENTIONAL_DIFFS.md）
    assert out == "select  1"
    # 语义等价：注释已移除、非注释 token 原序保留
    assert out.split() == ["select", "1"]


def test_b1_signature_aligned_with_clip_reference():
    """签名门禁（§4.2）：与真源 (s: str) -> str 逐参对齐（名/顺序/kind/default）。"""
    sig = inspect.signature(ALIAS)
    params = list(sig.parameters.values())
    assert len(params) == 1
    only = params[0]
    assert only.name == "s"
    assert only.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert only.default is inspect.Parameter.empty
    assert only.annotation is str
    assert sig.return_annotation is str


def test_b1_none_and_empty_safe():
    """边界四问：空输入/None 输入不抛、返回空串（对齐真源 ``s or ""`` 语义）。"""
    assert ALIAS("") == ""
    assert ALIAS(None) == ""


def test_b1_py36_guard_no_modern_syntax():
    """py3.6 守卫：本模块源码无 f-string / 海象（NamedExpr 用 getattr 降级）。"""
    import ast
    import os
    src_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "sql_utils.py")
    with open(src_path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            pytest.fail("sql_utils.py 含 f-string（py3.6 禁用）")
        named_expr = getattr(ast, "NamedExpr", None)
        if named_expr is not None and isinstance(node, named_expr):
            pytest.fail("sql_utils.py 含海象运算符（py3.6 禁用）")
