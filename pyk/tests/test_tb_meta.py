# -*- coding: utf-8 -*-
"""tb_meta 三层画像单测（T0.4.1 / A4.1 / A4.2）。

取数全部 mock（tb.get_all_partitions / tb.getCols / vkit.sql_rows），
不连真集群。运行口径：cd pyk && python -m pytest tests/test_tb_meta.py
（py3.6 判据走清 env runner）
"""
import ast
import os

import pytest

from vools.pyk import tb as _tb
from vools.pyk import tb_meta
from vools.pyk import vkit as _vkit

_PKG_DIR = os.path.dirname(os.path.abspath(tb_meta.__file__))

PROFILE_ROW = {
    "n": 1000,
    "d_ds": 3, "null_ds": 0, "min_ds": "20261101", "max_ds": "20261103",
    "d_region": 2, "null_region": 0, "min_region": "cn", "max_region": "us",
    "d_amount": 900, "null_amount": 10, "min_amount": "1", "max_amount": "999",
    "d_name": 2, "null_name": 0, "min_name": "a", "max_name": "b",
}


@pytest.fixture
def fake_sources(monkeypatch):
    """假数据源：分区清单 / 列清单 / SQL 轨迹。"""
    calls = []

    def fake_parts(full_table, order_desc=False, db_name="default"):
        calls.append(("parts", full_table))
        return ["ds=20261101", "ds=20261102", "ds=20261103"]

    def fake_cols(table_name, partition_cols_only=False, col_name_only=True,
                  return_df=True, db_name="default"):
        calls.append(("cols", table_name))
        return ["ds", "region", "amount", "name"]

    def fake_sql(sql):
        calls.append(("sql", sql))
        if sql.startswith("select count(1) n from"):
            return [{"n": 1000}]
        if sql.startswith("select count(1) n,"):
            return [PROFILE_ROW]
        if "group by" in sql:
            return [{"v": "cn", "n": 600}, {"v": "us", "n": 400}]
        return []

    monkeypatch.setattr(_tb, "get_all_partitions", fake_parts)
    monkeypatch.setattr(_tb, "getCols", fake_cols)
    monkeypatch.setattr(_vkit, "sql_rows", fake_sql)
    return calls


# ==================== A4.1 describe_table 三段结构 ====================

def test_a4_1_describe_table_has_part_profile_enum(fake_sources):
    """A4.1：describe_table 返回 part / profile / enums 三段。"""
    result = tb_meta.describe_table("db_demo", "tb_demo", ds="20261103",
                                    enum_max=3, top_n=5)
    assert result["ok"] is True
    assert set(["part", "profile", "enums"]).issubset(set(result.keys()))
    part = result["part"]
    assert part["db_name"] == "db_demo" and part["tb_name"] == "tb_demo"
    assert part["part_spec"] == "ds=20261103"
    assert part["part_ds"] == "20261103"
    assert part["row_cnt"] == 1000
    prof = result["profile"]
    assert prof["ok"] is True and prof["cols"] == 4
    assert set(["ds", "region", "amount", "name"]).issubset(
        set(prof["details"].keys()))
    assert prof["details"]["amount"]["is_enum"] == 0
    assert "name" in prof["enum_cols"]
    enums = result["enums"]
    assert enums["name"] == [{"v": "cn", "n": 600}, {"v": "us", "n": 400}]
    assert enums["region"] == enums["name"]
    # 取数轨迹：分区读 tb.py、画像/枚举走 vkit.sql_rows
    kinds = [c[0] for c in fake_sources]
    assert "parts" in kinds and "cols" in kinds
    sqls = [c[1] for c in fake_sources if c[0] == "sql"]
    assert any("count(distinct `region`)" in s for s in sqls)
    assert any("group by" in s for s in sqls)


def test_a4_1_get_enums_and_pick_part(fake_sources):
    """get_enums 按列返回 TopN；selector=month_end 月末分区选择。"""
    values = tb_meta.get_enums("db_demo", "tb_demo", "name",
                               ds="20261103", top_n=5)
    assert values == [{"v": "cn", "n": 600}, {"v": "us", "n": 400}]
    part = tb_meta.probe_partitions("db_demo", "tb_demo",
                                    selector="month_end", ds="20261103")
    # 假分区清单无月末日：按真源 _pick_part 语义返回空选择（不盲目回落最大 ds）
    assert not part["part_spec"] and part["part_ds"] == ""


def test_a4_1_probe_error_is_reported(monkeypatch):
    """分区读取异常不吞错：describe_table 返回 ok=False + err。"""
    def boom(*args, **kwargs):
        raise RuntimeError("mock metastore down")

    monkeypatch.setattr(_tb, "get_all_partitions", boom)
    result = tb_meta.describe_table("db_demo", "tb_demo", ds="20261103")
    assert result["ok"] is False
    assert "mock metastore down" in result["err"]


# ==================== A4.2 与 tb.py 无重复实现 ====================

def test_a4_2_no_duplicate_public_api_with_tb():
    """tb_meta 公共函数集恰为五层；不含 tb.py 元数据读取函数。"""
    here = os.path.dirname(os.path.abspath(__file__))
    tb_path = os.path.join(_PKG_DIR, "tb.py")
    with open(tb_path, "r", encoding="utf-8") as f:
        tb_src = f.read()
    with open(os.path.join(here, "test_tb_meta.py"),
              "r", encoding="utf-8") as f:
        assert "test_" in f.read()      # 本文件存在性锚点

    def public_functions(src):
        tree = ast.parse(src)
        return set(node.name for node in tree.body
                   if isinstance(node, (ast.FunctionDef, ast.ClassDef))
                   and not node.name.startswith("_"))

    tb_funcs = public_functions(tb_src)
    meta_funcs = set(tb_meta.__all__)
    assert meta_funcs == set(["probe_partitions", "profile_columns",
                              "probe_enums", "describe_table", "get_enums"])
    assert set(["getCols", "get_all_partitions", "vicTableInfo"]).issubset(tb_funcs)
    assert not meta_funcs.intersection(
        set(["getCols", "get_all_partitions", "vicTableInfo"]))


# ==================== A4.3 表名常量配置化 ====================

def test_a4_3_table_names_from_configs(monkeypatch):
    """env / configs 常量均可覆盖四张表名；restore 后模块常量复原。"""
    import importlib
    from vools.pyk import configs as cfg

    try:
        monkeypatch.setenv("PYK_TB_PART_DAILY", "custom_part_daily")
        monkeypatch.setattr(cfg, "TB_COL_DAILY", "custom_col_daily")
        reloaded = importlib.reload(tb_meta)
        assert reloaded.T_PART == "custom_part_daily"
        assert reloaded.T_COL == "custom_col_daily"
        assert cfg.tb_meta_tables()["part"] == "custom_part_daily"
        assert cfg.tb_meta_tables()["col"] == "custom_col_daily"
    finally:
        monkeypatch.undo()
        importlib.reload(tb_meta)

    assert tb_meta.T_PART == "vic_tb_part_daily"
    assert tb_meta.T_COL == "vic_tb_col_daily"


def test_a4_3_no_hardcoded_database_name():
    """tb_meta / configs 内四张表不带生产库名前缀。"""
    from vools.pyk import configs as cfg
    for key in ("part", "rule", "col", "enum"):
        table = cfg.tb_meta_tables()[key]
        assert "." not in table
        assert table.startswith("vic_tb_")
    cfg_path = os.path.join(_PKG_DIR, "configs.py")
    meta_path = os.path.join(_PKG_DIR, "tb_meta.py")
    for path in (cfg_path, meta_path):
        with open(path, "r", encoding="utf-8") as f:
            src = f.read()
        assert "ddsai_biz_nycindy_share_work" not in src
        assert "nabops" not in src
        assert "AAAAA/decos" not in src
    with open(meta_path, "r", encoding="utf-8") as f:
        meta_src = f.read()
    assert '"vic_tb_part_daily"' not in meta_src   # 常量只在 configs 定义


# ==================== py3.6 兼容守卫（getattr 降级，弹回#1 沿用） ====================

def _assert_py36_safe_source(src, label):
    tree = ast.parse(src, label)
    named_expr = getattr(ast, "NamedExpr", None)
    for node in ast.walk(tree):
        assert not isinstance(node, ast.JoinedStr), \
            label + ": f-string not allowed (py3.6)"
        if named_expr is not None:
            assert not isinstance(node, named_expr), \
                label + ": walrus not allowed (py3.6)"


def test_py36_safe_tb_meta_and_test_sources():
    with open(os.path.join(_PKG_DIR, "tb_meta.py"), "r",
              encoding="utf-8") as f:
        _assert_py36_safe_source(f.read(), "tb_meta.py")
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "test_tb_meta.py"),
              "r", encoding="utf-8") as f:
        _assert_py36_safe_source(f.read(), "test_tb_meta.py")
