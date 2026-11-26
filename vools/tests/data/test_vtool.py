# -*- coding: utf-8 -*-
"""vools.data.vtool 门禁（clip-api-dispatch 阶段 B-3 / T0.2.3）。

固定输入→期望输出对来自与 Clip 真源 ``common/vtool.py`` 的一次性对照实测
（8 组全一致：csv-utf8/gb18030/tsv/空文件/xlsx/read_file 分发/坏扩展名/stats）。
正式测试不依赖 D 盘真源路径。
"""
import ast
import inspect
import os

import pytest

from vools.data import vtool as vt

# ---------------- 签名门禁（§4.2：名/顺序/kind/default repr 对照真源写死） ----------------

EXPECTED_SIGS = {
    "read_delimited": [("path", "POSITIONAL_OR_KEYWORD", None)],
    "read_xlsx": [("path", "POSITIONAL_OR_KEYWORD", None),
                  ("want", "POSITIONAL_OR_KEYWORD", None)],
    "read_parquet": [("path", "POSITIONAL_OR_KEYWORD", None)],
    "read_file": [("path", "POSITIONAL_OR_KEYWORD", None),
                  ("sheet", "POSITIONAL_OR_KEYWORD", "None")],
    "compute_stats": [("headers", "POSITIONAL_OR_KEYWORD", None),
                      ("rows", "POSITIONAL_OR_KEYWORD", None)],
}


def _sig_of(func):
    sig = inspect.signature(func)
    out = []
    for name, p in sig.parameters.items():
        default = None if p.default is inspect.Parameter.empty else repr(p.default)
        out.append((name, str(p.kind), default))
    return out


@pytest.mark.parametrize("fname", sorted(EXPECTED_SIGS))
def test_b3_signature_aligned_with_clip_reference(fname):
    assert _sig_of(getattr(vt, fname)) == EXPECTED_SIGS[fname]


# ---------------- 行为等价（真源对照实测值写死） ----------------

def _write(path, text, encoding):
    with open(path, "w", encoding=encoding, newline="") as f:
        f.write(text)
    return path


def test_b3_read_delimited_utf8_sig_duplicate_headers(tmpdir):
    """utf-8-sig + 重名表头补 _2 + 短行补齐（真源对照 case csv-utf8）。"""
    p = _write(os.path.join(str(tmpdir), "a.csv"),
               "name,name,score\nalice,1,90\nbob,2\n", "utf-8-sig")
    got = vt.read_delimited(p)
    assert got["headers"] == ["name", "name_2", "score"]
    assert got["rows"] == [["alice", "1", "90"], ["bob", "2", ""]]
    assert got["fmt"] == "csv" and got["engine"] == "标准库 csv"
    assert "编码 utf-8-sig" in got["notes"][0] and "分隔符" in got["notes"][0]


def test_b3_read_delimited_gb18030_semicolon_sniff(tmpdir):
    """gb18030 编码探测 + 分号分隔符嗅探（真源对照 case csv-gb18030）。"""
    p = _write(os.path.join(str(tmpdir), "b.csv"),
               "城市;人口\n北京;2189万\n上海;2487万\n", "gb18030")
    got = vt.read_delimited(p)
    assert got["headers"] == ["城市", "人口"]
    assert got["rows"] == [["北京", "2189万"], ["上海", "2487万"]]
    assert "gb18030" in got["notes"][0]


def test_b3_read_delimited_tsv(tmpdir):
    p = _write(os.path.join(str(tmpdir), "c.tsv"), "id\tval\n1\tx\n", "utf-8")
    got = vt.read_delimited(p)
    assert got["fmt"] == "tsv" and got["headers"] == ["id", "val"]
    assert got["rows"] == [["1", "x"]]


def test_b3_read_delimited_empty_file(tmpdir):
    p = _write(os.path.join(str(tmpdir), "empty.csv"), "", "utf-8")
    got = vt.read_delimited(p)
    assert got["headers"] == [] and got["rows"] == []
    assert got["notes"] == ["文件为空"]


def test_b3_read_xlsx_openpyxl_path(tmpdir):
    """xlsx（openpyxl 生成 → openpyxl 引擎读回）；None 单元格规约为空串。"""
    openpyxl = pytest.importorskip("openpyxl")
    p = os.path.join(str(tmpdir), "d.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "数据"
    ws.append(["名称", "数量", "备注"])
    ws.append(["苹果", 3, None])
    ws.append(["香蕉", 12, "ok"])
    wb.save(p)

    got = vt.read_xlsx(p, "数据")
    assert got["engine"] == "openpyxl" and got["fmt"] == "xlsx"
    assert got["sheet"] == "数据"
    assert got["headers"] == ["名称", "数量", "备注"]
    assert got["rows"] == [["苹果", "3", ""], ["香蕉", "12", "ok"]]


def test_b3_read_xlsx_sheet_resolution(tmpdir):
    """sheet 名/序号两种寻址 + 不存在 sheet 抛 VToolError。"""
    openpyxl = pytest.importorskip("openpyxl")
    p = os.path.join(str(tmpdir), "s.xlsx")
    wb = openpyxl.Workbook()
    wb.active.title = "main"
    wb.create_sheet("second")
    wb.save(p)

    assert vt.read_xlsx(p, "second")["sheet"] == "second"
    assert vt.read_xlsx(p, "2")["sheet"] == "second"
    assert vt.read_xlsx(p, None)["sheet"] == "main"
    with pytest.raises(vt.VToolError) as ei:
        vt.read_xlsx(p, "nope")
    assert "nope" in str(ei.value)


def test_b3_read_parquet_requires_backend(tmpdir):
    """pyarrow/pandas 均缺失时抛 VToolError 带安装提示（惰性导入路径）。"""
    try:
        import pyarrow  # noqa: F401
        pytest.skip("pyarrow 已装，跳过缺依赖分支")
    except ImportError:
        pass
    p = os.path.join(str(tmpdir), "fake.parquet")
    with open(p, "wb") as f:
        f.write(b"PAR1 not a real parquet")
    try:
        import pandas  # noqa: F401
        # pandas 已装则走到 pd.read_parquet 解析失败分支
        with pytest.raises(vt.VToolError) as ei:
            vt.read_parquet(p)
        assert "pyarrow" in str(ei.value)
    except ImportError:
        with pytest.raises(vt.VToolError) as ei:
            vt.read_parquet(p)
        assert "pyarrow" in str(ei.value) and "安装" in str(ei.value)


def test_b3_read_file_dispatch_and_bad_ext(tmpdir):
    p = _write(os.path.join(str(tmpdir), "x.csv"), "a,b\n1,2\n", "utf-8")
    got = vt.read_file(p)
    assert got["headers"] == ["a", "b"]
    with pytest.raises(vt.VToolError) as ei:
        vt.read_file(p.replace(".csv", ".txt"))
    assert "不支持的文件格式" in str(ei.value)


def test_b3_compute_stats_numeric_and_text():
    """统计：numeric 列含 min/max/mean；text 列无统计键；空值不计 non_null。"""
    stats = vt.compute_stats(
        ["name", "score"],
        [["a", "1.5"], ["b", ""], ["c", "3"], ["d", "2,000"]])
    by_col = dict((s["col"], s) for s in stats)
    assert by_col["score"]["type"] == "numeric"
    assert by_col["score"]["non_null"] == 3
    assert by_col["score"]["min"] == 1.5
    assert by_col["score"]["max"] == 2000.0
    assert by_col["score"]["mean"] == (1.5 + 3 + 2000.0) / 3
    assert by_col["name"]["type"] == "text"
    assert "min" not in by_col["name"]
    assert by_col["name"]["non_null"] == 4


# ---------------- 惰性导入与 py3.6 守卫 ----------------

def test_b3_third_party_imports_are_lazy():
    """AST 静态断言：模块顶层无 openpyxl/pyarrow/pandas import（全部函数内惰性）。"""
    src_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "data", "vtool.py")
    with open(src_path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    third_party = {"openpyxl", "pyarrow", "pandas"}
    for node in tree.body:   # 只扫模块顶层
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) \
                else [node.module or ""]
            for n in names:
                assert n.split(".")[0] not in third_party, \
                    "顶层 import 第三方依赖: " + n


def test_b3_py36_guard_no_modern_syntax():
    import sys
    if sys.version_info >= (3, 7):
        src_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "data", "vtool.py")
        with open(src_path, "r", encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.JoinedStr):
                pytest.fail("vtool.py 含 f-string（py3.6 禁用）")
            named_expr = getattr(ast, "NamedExpr", None)
            if named_expr is not None and isinstance(node, named_expr):
                pytest.fail("vtool.py 含海象运算符（py3.6 禁用）")
