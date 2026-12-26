# -*- coding: utf-8 -*-
"""Clip 懒加载集成契约（packages/vsql 顶层分发镜像）。

模拟 D:/work/Clip/source/vools.py 的两个入口（不修改/依赖 Clip 文件）：
- vicText.toJob(): `from vsql import compile_text`
- vDF(use_vsql=True): `from vsql import compile_text` +
  `from vsql_runtime import default_runtime` +
  `job.emit_sql(default_runtime(), header=False)`
"""
import os
import sys

import pytest


_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_PKG_DIR = os.path.join(_ROOT, "packages", "vsql")
_FIXTURE = os.path.join(_ROOT, "vools", "tests", "sql", "fixtures",
                        "clip_20261221", "month_profit_wide_min.vsql")


def _load_top_level_package(monkeypatch):
    monkeypatch.syspath_prepend(_PKG_DIR)
    for name in list(sys.modules):
        if name == "vsql" or name.startswith("vsql.") or name == "vsql_runtime":
            monkeypatch.delitem(sys.modules, name, raising=False)
    import vsql
    import vsql_runtime
    return vsql, vsql_runtime


def test_vsql_package_exports_and_runtime_shim(monkeypatch):
    vsql, vsql_runtime = _load_top_level_package(monkeypatch)
    assert callable(vsql.compile_text)
    assert callable(vsql.run_vsql)
    assert callable(vsql.default_runtime)
    assert callable(vsql.get_months)
    assert vsql_runtime.default_runtime is vsql.default_runtime
    assert vsql_runtime.DateUnboundError is vsql_runtime.DateUnbound
    assert vsql_runtime.Runtime is vsql.Runtime


def test_clip_victext_tojob_lazy_contract(monkeypatch):
    vsql, _ = _load_top_level_package(monkeypatch)

    class FakeVicText(object):
        def __init__(self, text):
            self.text = text

        def toJob(self):
            from vsql import compile_text
            return compile_text(self.text)

    job = FakeVicText(
        "--@var { A <- 'x' ; }\nselect '${A}' as a;").toJob()
    assert job.path == "<text>"
    out = job.emit_sql(vsql.Runtime(run_date="20261130"), header=False)
    assert out.strip() == "select 'x' as a;"


def test_clip_vdf_use_vsql_lazy_contract(monkeypatch):
    vsql, vsql_runtime = _load_top_level_package(monkeypatch)
    seen = {}

    def fake_vdf(source, cols=None, pos_name=None, source_type="hive",
                 view_name="", cache=False, use_vsql=False):
        if use_vsql:
            from vsql import compile_text
            from vsql_runtime import default_runtime
            job = compile_text(source, "<vdf>")
            source = job.emit_sql(default_runtime(), header=False).strip()
            seen["runtime"] = default_runtime
        return source

    sql = fake_vdf(
        "--@var { A <- 'x' ; }\nselect '${A}' as a;", use_vsql=True)
    assert sql == "select 'x' as a;"
    assert seen["runtime"] is vsql_runtime.default_runtime


def test_mirror_fixture_dry_run_and_strict_residual(monkeypatch):
    vsql, _ = _load_top_level_package(monkeypatch)
    out = vsql.run_vsql(
        _FIXTURE, run_date="20261130", dry_run=True, strict=True,
        check=False, out_dss=["20260131", "20260228"],
        scan_dss="20251231,20260131,20260228", DSS="20260228")
    assert "'20251231','20260131','20260228'" in out
    assert "partition (ob_date)" in out
    assert "--@" not in out

    with pytest.raises(vsql.MissingVar):
        vsql.run_vsql("select '${NOPE}';", run_date="20261130",
                      dry_run=True, strict=True)
    passthrough = vsql.run_vsql(
        "select '${NOPE}';", run_date="20261130", dry_run=True, strict=False)
    assert "${NOPE}" in passthrough


def test_top_level_package_import_is_independent_of_vools(monkeypatch):
    """模拟 p3 单文件 vools.py 共存：包路径下只需 vsql + vsql_runtime。"""
    vsql, vsql_runtime = _load_top_level_package(monkeypatch)
    mod_file = os.path.abspath(vsql.__file__).replace("\\", "/")
    assert mod_file.endswith("/packages/vsql/vsql/__init__.py")
    assert os.path.basename(vsql_runtime.__file__) == "vsql_runtime.py"
