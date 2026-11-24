# -*- coding: utf-8 -*-
"""vools.pyk.vkit 单测（T0.3.1，验收断言 A3.1 纯函数层 / A3.3 / py3.6 守卫）。

Spark 相关（df_toCsv/sql_rows 等）以 mock 口径在 T0.3.2 的 run_sql_steps
轨迹测试覆盖；本文件聚焦不依赖 pyspark 的纯函数层。

运行口径：cd pyk && python -m pytest tests/test_vkit.py
（py3.6 代理判据命令走清 env runner，见 fist-mbt/.fist-mbt/tmp/py36_check_runner.py）
"""
import ast
import os
import sys

import pytest

from vools.pyk import vkit
from vools.pyk.configs import default_db, share_dir

_PKG_DIR = os.path.dirname(os.path.abspath(vkit.__file__))


# ==================== A3.1 纯函数层（p3 代理另行实测，见验证记录） ====================

def test_a3_1_ds_range_closed_interval():
    assert vkit.ds_range("20261101", "20261103") == \
        ["20261101", "20261102", "20261103"]
    # 单日闭区间
    assert vkit.ds_range("20261101", "20261101") == ["20261101"]
    # 任意形态输入
    assert vkit.ds_range("2026-11-01", "20261102") == \
        ["20261101", "20261102"]


def test_a3_1_ds_family():
    assert vkit.ds_add("20261031", 1) == "20261101"
    assert vkit.ds_add("20261101", -1) == "20261031"
    assert vkit.ds_last(3, end="20261103") == \
        ["20261101", "20261102", "20261103"]
    # ds(diff, base=...) 不触碰 run_date
    assert vkit.ds(2, base="20261101") == "20261103"
    assert vkit.ds(-1, base="20261101") == "20261031"


def test_a3_1_share_absolute_passthrough_and_join(monkeypatch, tmpdir):
    monkeypatch.setattr(vkit, "SHARE_DIR", str(tmpdir))
    assert vkit.share("a.csv") == os.path.join(str(tmpdir), "a.csv")
    # 真源口径的双斜杠 / /mnt / file:// / 盘符 / UNC 均原样透传
    assert vkit.share("//srv/share/x.csv") == "//srv/share/x.csv"
    assert vkit.share("/mnt/data/x.csv") == "/mnt/data/x.csv"
    assert vkit.share("file:///x/y.csv") == "file:///x/y.csv"
    assert vkit.share("C:\\abs\\path.csv") == "C:\\abs\\path.csv"
    assert vkit.share("\\\\srv\\share\\x.csv") == "\\\\srv\\share\\x.csv"
    with pytest.raises(ValueError):
        vkit.share("")


def test_a3_1_write_rows_atomic_with_header(tmpdir):
    path = os.path.join(str(tmpdir), "out", "rows.csv")
    target, n = vkit.write_rows([["profile", "1"], ["part", "2"]],
                                ["step", "v"], path)
    assert target == path and n == 2
    with open(path, "r", encoding="utf-8-sig") as f:
        lines = f.read().splitlines()
    assert lines[0] == "step,v"
    assert lines[1] == "profile,1"
    assert not os.path.exists(path + ".tmp")      # tmp 已 rename
    # 覆盖写：旧行被替换
    vkit.write_rows([["x"]], ["step"], path)
    with open(path, "r", encoding="utf-8-sig") as f:
        assert f.read().splitlines() == ["step", "x"]


def test_a3_1_full_table_default_from_configs(monkeypatch):
    import vools.pyk.configs as cfg
    monkeypatch.setattr(cfg, "_DEFAULT_DB", "neutral_default_db")
    monkeypatch.setattr(vkit, "SHARE_DIR", "x")   # 语义隔离，防误用
    assert vkit.full_table("tb") == "neutral_default_db.tb"
    assert vkit.full_table("db.tb") == "db.tb"
    assert vkit.full_table("tb", db="explicit") == "explicit.tb"


def test_a3_1_import_without_pyspark():
    """子进程导入成功；无 pyspark 的解释器上额外断言不泄漏 pyspark
    （本机 default py3.13 装有 pyspark，vools 生态按需加载属正常）。"""
    import subprocess
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(_PKG_DIR)))
    pyk_root = os.path.dirname(os.path.dirname(_PKG_DIR))
    code = (
        "import sys\n"
        "sys.path.insert(0, %r)\n"
        "sys.path.insert(0, %r)\n"
        "import vools.pyk.vkit as m\n"
        "assert callable(m.toCsv), 'toCsv missing'\n"
        "try:\n"
        "    import pyspark\n"
        "    has_spark = True\n"
        "except ImportError:\n"
        "    has_spark = False\n"
        "if not has_spark:\n"
        "    assert 'pyspark' not in sys.modules, 'pyspark leaked'\n"
        "print('ok')\n" % (repo_root, pyk_root)
    )
    out = subprocess.check_output([sys.executable, "-c", code])
    assert b"ok" in out


# ==================== A3.3 路径字面量扫描 ====================

def test_a3_3_no_clip_path_literals():
    with open(os.path.join(_PKG_DIR, "vkit.py"), "r", encoding="utf-8") as f:
        src = f.read()
    assert "D:/work/Clip" not in src
    assert "D:\\\\work\\\\Clip" not in src
    assert "AAAAA/decos" not in src
    assert "AAAAA\\\\decos" not in src
    # configs 化：SHARE_DIR 不落生产路径字面量（中性默认在 configs）
    assert "nabops" not in src and "/mnt/" not in src


# ==================== py3.6 兼容守卫（getattr 降级模板，弹回#1 沿用） ====================

def _assert_py36_safe_source(src, label):
    """py3.6 兼容守卫：禁 f-string（ast.JoinedStr）与 walrus。

    ast.NamedExpr 自 py3.8 才存在：getattr 取不到时跳过 walrus 断言
    （py3.6 语法层 walrus 本就是 SyntaxError，覆盖严格等价）。
    """
    tree = ast.parse(src, label)
    named_expr = getattr(ast, "NamedExpr", None)
    for node in ast.walk(tree):
        assert not isinstance(node, ast.JoinedStr), \
            label + ": f-string not allowed (py3.6)"
        if named_expr is not None:
            assert not isinstance(node, named_expr), \
                label + ": walrus not allowed (py3.6)"


def test_py36_safe_vkit_source():
    with open(os.path.join(_PKG_DIR, "vkit.py"), "r", encoding="utf-8") as f:
        _assert_py36_safe_source(f.read(), "vkit.py")


def test_py36_safe_test_module():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "test_vkit.py"), "r", encoding="utf-8") as f:
        _assert_py36_safe_source(f.read(), "test_vkit.py")
