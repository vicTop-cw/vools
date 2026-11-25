# -*- coding: utf-8 -*-
"""vools.universal_compress 薄适配门禁（clip-api-dispatch 阶段 B-2 / T0.2.2）。

签名与常量期望值取自 Clip 真源 ``common/universal_compress.py`` 只读实测
（rhoute：rhop/vools/rhop/compress.py 与真源逐字同构，将来 vools.rhop.compress
落盘后签名即匹配）。转发行为用 fake rhop 注入验证轨迹，不连真实现。
"""
import inspect
import sys
import pytest

from vools import universal_compress as uc


def test_b2_constants_match_clip_reference():
    """3 常量与真源逐个一致。"""
    assert uc.ALGO_DEFAULT == "lzma"
    assert uc.N_DEFAULT == 1024
    assert uc.MAX_BYTES_DEFAULT == 8 * 1024 * 1024


def _sig_of(func):
    sig = inspect.signature(func)
    out = []
    for name, p in sig.parameters.items():
        default = None if p.default is inspect.Parameter.empty else repr(p.default)
        out.append((name, str(p.kind), default))
    return out


# Clip 真源逐参期望（只读实测写死；default repr 与真源 def 时求值一致）
EXPECTED_SIGS = {
    "read_meta": [("s", "POSITIONAL_OR_KEYWORD", None)],
    "compress_bytes": [("raw", "POSITIONAL_OR_KEYWORD", None),
                       ("algo", "POSITIONAL_OR_KEYWORD", "'lzma'"),
                       ("raises", "POSITIONAL_OR_KEYWORD", "True")],
    "restore_bytes": [("csv_rows", "POSITIONAL_OR_KEYWORD", None),
                      ("target", "POSITIONAL_OR_KEYWORD", None),
                      ("raises", "POSITIONAL_OR_KEYWORD", "True")],
    "compress_file": [("file", "POSITIONAL_OR_KEYWORD", None),
                      ("N", "POSITIONAL_OR_KEYWORD", "None"),
                      ("MaxRows", "POSITIONAL_OR_KEYWORD", "50000"),
                      ("max_bytes", "POSITIONAL_OR_KEYWORD", "8388608"),
                      ("algo", "POSITIONAL_OR_KEYWORD", "'lzma'"),
                      ("raises", "POSITIONAL_OR_KEYWORD", "True")],
    "restore_file": [("csv_file", "POSITIONAL_OR_KEYWORD", None),
                     ("target", "POSITIONAL_OR_KEYWORD", None),
                     ("raises", "POSITIONAL_OR_KEYWORD", "True")],
    "unpack_files": [("paths", "POSITIONAL_OR_KEYWORD", None),
                     ("target", "POSITIONAL_OR_KEYWORD", None),
                     ("meta_out", "POSITIONAL_OR_KEYWORD", "None")],
    "pack_bytes": [("raw", "POSITIONAL_OR_KEYWORD", None),
                   ("name", "POSITIONAL_OR_KEYWORD", None),
                   ("task", "POSITIONAL_OR_KEYWORD", "''"),
                   ("ds", "POSITIONAL_OR_KEYWORD", "''"),
                   ("note", "POSITIONAL_OR_KEYWORD", "''"),
                   ("part", "POSITIONAL_OR_KEYWORD", "'1/1'"),
                   ("n", "POSITIONAL_OR_KEYWORD", "1024"),
                   ("max_bytes", "POSITIONAL_OR_KEYWORD", "8388608"),
                   ("algo", "POSITIONAL_OR_KEYWORD", "'lzma'"),
                   ("raises", "POSITIONAL_OR_KEYWORD", "True")],
}


@pytest.mark.parametrize("fname", sorted(EXPECTED_SIGS))
def test_b2_signature_aligned_with_clip_reference(fname):
    """签名门禁（§4.2）：7 公开名逐参（名/顺序/kind/default repr）与真源一致。"""
    assert _sig_of(getattr(uc, fname)) == EXPECTED_SIGS[fname]


def test_b2_missing_rhop_raises_clear_error(monkeypatch):
    """rhop 缺失：抛 ImportError 且带安装提示（fail-closed，不静默兜底）。

    sys.modules 置 None 是标准禁 import 手法：import_module 命中 None 条目
    直接抛 ImportError，与部署环境（无 rhop wheel）行为一致。
    """
    monkeypatch.setitem(sys.modules, "vools.rhop", None)
    monkeypatch.setitem(sys.modules, "vools.rhop.compress", None)
    with pytest.raises(ImportError) as ei:
        uc.read_meta("k=v")
    msg = str(ei.value)
    assert "rhop" in msg and "安装" in msg, msg


def test_b2_real_backend_reachable_under_conftest():
    """conftest 注入 rhop/ 后 vools.rhop.compress 真实现可达且行为正确。

    rhop-vools 的 compress.py 与 Clip 真源逐字同构——适配层转发即真源行为。
    """
    assert uc.read_meta("k1=v1;k2=v2") == {"k1": "v1", "k2": "v2"}
    rows = uc.compress_bytes(b"hello clip")
    assert isinstance(rows, list) and rows
    assert any(r[0] == 0 for r in rows)   # meta 行 xh=0（ALGO=lzma;...）
    assert any(r[0] != 0 for r in rows)   # 数据行（base64 content）
    blob = uc.pack_bytes(b"abc", "n1", ds="20261101")
    assert isinstance(blob, list) and len(blob) >= 2


def _install_fake_rhop(monkeypatch, calls):
    fake_mod = type(sys)("vools.rhop")
    fake_compress = type(sys)("vools.rhop.compress")

    def _rec(name):
        def fn(*args, **kwargs):
            calls.append((name, args, kwargs))
            return "sentinel:" + name
        return fn

    for n in ("read_meta", "compress_bytes", "restore_bytes", "compress_file",
              "restore_file", "unpack_files", "pack_bytes"):
        setattr(fake_compress, n, _rec(n))
    fake_mod.compress = fake_compress
    monkeypatch.setitem(sys.modules, "vools.rhop", fake_mod)
    monkeypatch.setitem(sys.modules, "vools.rhop.compress", fake_compress)


def test_b2_forwarding_trace_with_fake_rhop(monkeypatch):
    """fake rhop 注入：7 公开名转发轨迹（函数名 + 参数透传）逐项正确。"""
    calls = []
    _install_fake_rhop(monkeypatch, calls)

    assert uc.read_meta("k=v") == "sentinel:read_meta"
    assert uc.compress_bytes(b"x") == "sentinel:compress_bytes"
    assert uc.compress_bytes(b"x", algo="zlib", raises=False) == \
        "sentinel:compress_bytes"
    assert uc.restore_bytes([("1", "c")], "t.bin") == "sentinel:restore_bytes"
    assert uc.compress_file("a.csv", N=5) == "sentinel:compress_file"
    assert uc.restore_file("a.csv", "out.bin") == "sentinel:restore_file"
    assert uc.unpack_files(["p.csv"], "target") == "sentinel:unpack_files"
    assert uc.pack_bytes(b"x", "n1", ds="20261101") == "sentinel:pack_bytes"

    names = [c[0] for c in calls]
    assert names == ["read_meta", "compress_bytes", "compress_bytes",
                     "restore_bytes", "compress_file", "restore_file",
                     "unpack_files", "pack_bytes"]
    # 参数透传抽查：关键字逐字转发
    assert calls[2][2] == {"algo": "zlib", "raises": False}
    assert calls[4][2] == {"N": 5, "MaxRows": 50000,
                           "max_bytes": 8388608, "algo": "lzma", "raises": True}
    assert calls[7][1] == (b"x", "n1")
    assert calls[7][2]["ds"] == "20261101"
    assert calls[7][2]["n"] == 1024 and calls[7][2]["algo"] == "lzma"


def test_b2_py36_guard_no_modern_syntax():
    """py3.6 守卫：适配层无 f-string / 海象。"""
    import ast
    import os
    src_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "universal_compress.py")
    with open(src_path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            pytest.fail("universal_compress.py 含 f-string（py3.6 禁用）")
        named_expr = getattr(ast, "NamedExpr", None)
        if named_expr is not None and isinstance(node, named_expr):
            pytest.fail("universal_compress.py 含海象运算符（py3.6 禁用）")
