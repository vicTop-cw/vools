# -*- coding: utf-8 -*-
"""阶段C-1（clip-api-dispatch T0.3.1）：pyk 四模块对 Clip 真源覆盖度核对。

覆盖：vkit 日期函数改调 vools.datetime 后的行为等价（含 a>b 守卫）、
json_udfs.register_plain 与真源逐参对齐、四模块公开面核对结论。
py3.6 兼容：无 f-string / 海象。
"""
import ast
import datetime
import inspect
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "pyk"))

from vools.pyk import json_udfs as ju     # noqa: E402
from vools.pyk import vkit                # noqa: E402


def _stdlib_ds_range(start, end):
    """参考实现：改调前的纯 stdlib 闭区间语义。"""
    da = datetime.datetime.strptime(start, "%Y%m%d")
    db = datetime.datetime.strptime(end, "%Y%m%d")
    out = []
    while da <= db:
        out.append(da.strftime("%Y%m%d"))
        da += datetime.timedelta(days=1)
    return out


@pytest.mark.parametrize("a,b", [
    ("20240101", "20240103"),
    ("20240101", "20240101"),      # 单日闭区间
    ("20231231", "20240102"),      # 跨年
    ("20240228", "20240301"),      # 闰年 2 月
    ("20260101", "20261231"),      # 跨年大区间
])
def test_c1_ds_range_matches_stdlib_reference(a, b):
    """改调 vools.datetime 后与原 stdlib 语义逐项一致。"""
    assert vkit.ds_range(a, b) == _stdlib_ds_range(a, b)


def test_c1_ds_range_start_after_end_returns_empty():
    """守卫：start>end 返回空列表（get_date_range 会自动升序，此处必须拦截）。"""
    assert vkit.ds_range("20240103", "20240101") == []
    assert vkit.ds_range("20240101", "20240101") != []


def test_c1_ds_range_uses_vools_datetime_backend():
    """确认改调生效：调用轨迹经过 vools.datetime.get_date_range。"""
    from vools import datetime as vdt
    called = []
    real = vdt.get_date_range

    def spy(*args, **kwargs):
        called.append((args, kwargs))
        return real(*args, **kwargs)

    vdt.get_date_range = spy
    try:
        out = vkit.ds_range("20240101", "20240102")
    finally:
        vdt.get_date_range = real
    assert called, "未经过 vools.datetime.get_date_range"
    assert out == ["20240101", "20240102"]


def test_c1_ds_last_matches_reference():
    """ds_last 与改调前语义一致（升序、含 end、跨月正确）。"""
    assert vkit.ds_last(3, "20240103") == ["20240101", "20240102", "20240103"]
    assert vkit.ds_last(2, "20240301") == ["20240229", "20240301"]
    assert vkit.ds_last(1, "20240101") == ["20240101"]


def test_c1_ds_add_and_ds_unchanged():
    """ds/ds_add 保持纯 stdlib 语义（core 无等价助手，未改调）。"""
    assert vkit.ds_add("20240101", 1) == "20240102"
    assert vkit.ds(-1, base="20240101") == "20231231"
    assert vkit.ds(0, base="20240101") == "20240101"


def test_c1_register_plain_signature_aligned_with_clip_reference():
    """register_plain 与真源逐参对齐：(spark, sc=None, decos_dir=None)。"""
    sig = inspect.signature(ju.register_plain)
    params = list(sig.parameters.values())
    assert [p.name for p in params] == ["spark", "sc", "decos_dir"]
    assert params[1].default is None and params[2].default is None
    assert params[1].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert params[2].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD


def test_c1_register_plain_uses_decos_dir_for_addpyfile(tmpdir):
    """decos_dir 缺省取本模块目录；显式传入则用传入目录拼 json_udfs.py。"""
    added = []

    class _FakeSC(object):
        def addPyFile(self, path):
            added.append(path)

    class _FakeSpark(object):
        sparkContext = _FakeSC()

        class udf(object):
            @staticmethod
            def register(name, fn):
                return None

    # 缺省：应 addPyFile 本模块目录下的 json_udfs.py
    ju.register_plain(_FakeSpark())
    assert added[-1].endswith(os.path.join("vools", "pyk", "json_udfs.py"))

    # 显式 decos_dir
    added[:] = []
    ju.register_plain(_FakeSpark(), decos_dir=str(tmpdir))
    assert added[-1] == os.path.join(str(tmpdir), "json_udfs.py")


def test_c1_public_surface_coverage_vs_clip_reference():
    """四模块公开面核对：pyk 已覆盖真源关键公开名（不补项见模块注释）。"""
    # look_upon：真源关键公开面全覆盖
    for name in ("LookUpon", "TaskFunctionError", "TaskAlreadyLocked",
                 "MaxRetriesExceeded", "add_tasks", "query_tasks", "init_tasks",
                 "run_until_done", "get_replaced_sql", "run_done", "reset_tasks",
                 "run_doneEx", "update_failed_to_pending"):
        from vools.pyk import look_upon
        assert hasattr(look_upon, name), "look_upon 缺 " + name

    # json_udfs：8 纯函数 + 两个注册入口
    for name in ("loads_safe", "paths_of", "leaf_keys_of", "top_keys_of",
                 "get_of", "has_of", "type_of", "arr_size_of",
                 "register_all", "register_plain"):
        assert hasattr(ju, name), "json_udfs 缺 " + name

    # tb_meta：W4 已裁定的五层公开面
    from vools.pyk import tb_meta
    for name in ("probe_partitions", "profile_columns", "probe_enums",
                 "describe_table", "get_enums"):
        assert hasattr(tb_meta, name), "tb_meta 缺 " + name

    # vkit：真源工具面（hdfs 三函数不在 pyk 定位内，见 deliverable 核对结论）
    for name in ("share", "ensure_dir", "write_rows", "df_toCsv", "sql_rows",
                 "run_sql_steps", "mail_csv", "finish", "run_ds", "ds",
                 "ds_add", "ds_range", "ds_last", "full_table", "location"):
        assert hasattr(vkit, name), "vkit 缺 " + name


def test_c1_py36_guard_on_changed_modules():
    """py3.6 守卫：vkit.py 与 json_udfs.py 无 f-string / 海象。"""
    for rel in ("vkit.py", "json_udfs.py"):
        path = os.path.join(REPO, "pyk", "vools", "pyk", rel)
        with open(path, "r", encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.JoinedStr):
                pytest.fail(rel + " 含 f-string（py3.6 禁用）")
            named_expr = getattr(ast, "NamedExpr", None)
            if named_expr is not None and isinstance(node, named_expr):
                pytest.fail(rel + " 含海象运算符（py3.6 禁用）")
