# -*- coding: utf-8 -*-
"""vools.data.pack 单测（T0.1.2，验收断言 A1.1–A1.5）。

真源交叉验证（A1.3）：测试内以 sys.path 注入方式加载 Clip 真源模块
D:/work/Clip/Jump/p0/compress_table.py（只读，仅测试用）；真源不在本机时
相关用例 skip，不误报失败。

Python 3.6 兼容守卫：本文件与 pack.py 均禁 f-string/walrus（A1.5）。
测试运行口径：本机 Python 3.13（pytest），语法守卫用文本断言 + compile 兜底。
"""
import ast
import hashlib
import inspect
import os
import random
import re
import sys

import pytest

from vools.data import pack

CLIP_P0 = "D:/work/Clip/Jump/p0"


def _load_true_source():
    """注入 Clip p0 真源路径并加载 compress_table 模块（仅测试用，只读）。"""
    if not os.path.isdir(CLIP_P0):
        pytest.skip("Clip 真源目录不在本机: %s" % CLIP_P0)
    if CLIP_P0 not in sys.path:
        sys.path.insert(0, CLIP_P0)
    import compress_table as ct
    return ct


def _write_tmp(tmpdir, name, data):
    path = os.path.join(str(tmpdir), name)
    with open(path, "wb") as f:
        f.write(data)
    return path


def _read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


# ==================== A1.1 二进制 round-trip（含不可见字符） ====================

def test_a1_1_binary_roundtrip_all_byte_values():
    raw = bytes(range(256)) * 500 + b"\x00\xff\xfe\x01\x02binary\x00junk\x1b[0m"
    rows = pack.pack_bytes(raw, "bin.dat", algo="lzma", n=128)
    assert rows[0][0] == 0
    out = pack.unpack_rows(rows)
    assert out == raw


def test_a1_1_binary_roundtrip_random_and_algo_matrix():
    rnd = random.Random(20261124)
    raw = bytes(rnd.getrandbits(8) for _ in range(70001))
    for algo in ("lzma", "gzip", "bz2", "zip"):
        rows = pack.pack_bytes(raw, "r.bin", algo=algo, n=256)
        assert pack.unpack_rows(rows) == raw, algo


# ==================== A1.2 pack_file -> unpack_to_file sha256 一致 ====================

def test_a1_2_pack_file_unpack_to_file_sha256(tmpdir):
    rnd = random.Random(42)
    raw = bytes(rnd.getrandbits(8) for _ in range(50000))
    src = _write_tmp(tmpdir, "source.parquet.bin", raw)
    rows = pack.pack_file(src, algo="lzma", n=512)
    # meta 里 ORIG 应为源文件名（urlquote 形态）
    meta = pack.read_meta(rows[0][1])
    assert meta["ORIG"] == "source.parquet.bin"
    out = os.path.join(str(tmpdir), "out", "restored.parquet.bin")
    target = pack.unpack_to_file(rows, out)
    assert target == out
    assert hashlib.sha256(_read_bytes(out)).hexdigest() == \
        hashlib.sha256(raw).hexdigest()


# ==================== A1.3 协议 100% 兼容（双向，硬断言） ====================

def test_a1_3a_our_csv_fed_to_true_source_unpack_files(tmpdir):
    """(a) pack 产出 CSV -> 真源 compress_table.unpack_files 完整还原。"""
    ct = _load_true_source()
    rnd = random.Random(7)
    raw = bytes(rnd.getrandbits(8) for _ in range(30000)) + b"\x00tail\x00"
    rows = pack.pack_bytes(raw, "cross.bin", algo="lzma", n=100,
                           task="T-CROSS", ds="20261124", note="n1")
    csv_path = _write_tmp(tmpdir, "cross.csv",
                          pack.rows_to_csv_text(rows).encode("utf-8"))
    target = os.path.join(str(tmpdir), "restored_cross.bin")
    meta_out = {}
    ct.unpack_files(csv_path, target, meta_out=meta_out)
    assert _read_bytes(target) == raw
    # 真源解析出的 meta 与我们写入的 meta 逐字段一致
    ours = pack.read_meta(rows[0][1])
    for k, v in ours.items():
        assert meta_out[k] == v, k


def test_a1_3a_chain_csv_fed_to_true_source_unpack_files_multi(tmpdir):
    """(a 补) 链式多文件协议：pack_files 产出 CSV -> 真源 unpack_files_multi 还原。"""
    ct = _load_true_source()
    rnd = random.Random(99)
    blobs = [bytes(rnd.getrandbits(8) for _ in range(5000 * (i + 1)))
             for i in range(3)]
    paths = [_write_tmp(tmpdir, "f%d.bin" % i, b) for i, b in enumerate(blobs)]
    batches = pack.pack_files(paths, n=128, max_b64_bytes=8 * 1024 * 1024)
    assert len(batches) == 1                 # 单批装下，走链式协议
    csv_path = _write_tmp(tmpdir, "chain.csv",
                          pack.rows_to_csv_text(batches).encode("utf-8"))
    out_dir = os.path.join(str(tmpdir), "chain_out")
    results = ct.unpack_files_multi(csv_path, out_dir)
    assert len(results) == 3
    for i, (res, blob) in enumerate(zip(results, blobs)):
        assert res["ok"], res["error"]
        assert res["name"] == "f%d.bin" % i
        assert _read_bytes(res["target"]) == blob


def test_a1_3b_true_source_pack_bytes_fed_to_unpack_rows():
    """(b) 真源 pack_bytes 产出的旧包 -> pack.unpack_rows 完整还原。"""
    ct = _load_true_source()
    rnd = random.Random(1234)
    raw = bytes(rnd.getrandbits(8) for _ in range(20000))
    theirs = ct.pack_bytes(raw, "old.bin", task="OLD", ds="20261123",
                           note="legacy", part="3/4", n=64, algo="lzma")
    assert pack.unpack_rows(theirs) == raw
    theirs_gzip = ct.pack_bytes(raw, "old.gz", n=64, algo="gzip")
    assert pack.unpack_rows(theirs_gzip) == raw


def test_a1_3b_true_source_compress_split_fed_to_unpack_rows(tmpdir):
    """(b 补) 真源 compress_split：单包旧协议 + 分片多包，unpack_rows 都能还原。"""
    ct = _load_true_source()
    rnd = random.Random(555)
    small = bytes(rnd.getrandbits(8) for _ in range(8000))
    small_path = _write_tmp(tmpdir, "small.bin", small)
    batches = ct.compress_split(small_path, max_b64_bytes=8 * 1024 * 1024,
                                N=64, algo="lzma")
    assert len(batches) == 1                 # 单包：旧单文件协议
    assert pack.unpack_rows(list(batches[0])) == small

    big = bytes(rnd.getrandbits(8) for _ in range(120000))
    big_path = _write_tmp(tmpdir, "big.bin", big)
    split_batches = ct.compress_split(big_path, max_b64_bytes=20000,
                                      N=64, algo="lzma")
    assert len(split_batches) > 1            # 分片协议
    packets = [list(b) for b in split_batches]
    assert pack.unpack_rows(packets) == big
    # 缺片要明确报错
    with pytest.raises(Exception):
        pack.unpack_rows(packets[:-1])


def test_a1_3_meta_field_by_field_compat():
    """meta 行字段名、顺序、取值语义与真源 pack_bytes 逐字段一致。

    本模块压缩方向沿用真源逐字节的 stdlib 调用（见 pack.py docstring），
    同一解释器下同 algo 同输入压缩字节相同，故除 TS（时间戳）外逐字段相等。
    """
    ct = _load_true_source()
    raw = b"meta compat probe" * 21
    kwargs = dict(task="T1", ds="20261124", note="n1", part="2/3",
                  n=16, algo="gzip")
    ours = pack.pack_bytes(raw, "meta.csv", **kwargs)
    theirs = ct.pack_bytes(raw, "meta.csv", **kwargs)
    om = pack.read_meta(ours[0][1])
    tm = ct.read_meta(theirs[0][1])
    # 字段名与顺序逐字段一致
    assert list(om.keys()) == list(tm.keys())
    # 取值逐字段一致（TS 仅断言同格式，时间戳本身随时刻变化）
    for k in om:
        if k == "TS":
            assert re.match(r"^\d{14}$", om[k]), k
            assert re.match(r"^\d{14}$", tm[k]), k
        else:
            assert om[k] == tm[k], k
    # 字段语义抽查：ORIG 走 urlquote、ROWS 与实际数据行数一致
    assert om["ORIG"] == "meta.csv"
    assert int(om["ROWS"]) == len(ours) - 1
    assert [xh for xh, _ in ours[1:]] == list(range(1, len(ours)))


def test_a1_3_our_pack_fed_to_unpack_rows_all_algos_roundtrip():
    rnd = random.Random(2026)
    raw = bytes(rnd.getrandbits(8) for _ in range(12345))
    for algo in ("lzma", "gzip", "bz2", "zip"):
        rows = pack.pack_bytes(raw, "rt_%s.bin" % algo, algo=algo, n=97)
        assert pack.unpack_rows(rows) == raw, algo


# ==================== A1.4 边界 ====================

def test_a1_4_empty_bytes_and_single_byte():
    out = pack.unpack_rows(pack.pack_bytes(b"", "empty.bin", n=8))
    assert out == b""
    out = pack.unpack_rows(pack.pack_bytes(b"\x00", "one.bin", n=8))
    assert out == b"\x00"


def test_a1_4_chunk_boundary_plus_minus_one():
    """跨分片边界：base64 总长恒为 4 的倍数，故分片边界形态是
    「末行不满」与「恰好整除」两类。对固定 n 扫描原始长度，要求：
    (1) 每个长度 round-trip 正确且 ROWS == ceil(b64_len / n)；
    (2) 覆盖到恰好整除（b64_len % n == 0，chunk 满行）与临界 +1 跳行
        （raw_len 增加 1 字节导致 ROWS 从 k 变 k+1，即 chunk±1）两种形态。
    """
    for n in (6, 64):                        # 6 不是 4 的倍数，覆盖更多余数形态
        exact_fill_seen = False
        row_jump_seen = False
        prev_rows = None
        for raw_len in range(0, 300):
            raw = bytes((i * 37 + 11) % 256 for i in range(raw_len))
            rows = pack.pack_bytes(raw, "edge.bin", algo="lzma", n=n)
            meta = pack.read_meta(rows[0][1])
            comp = int(meta["COMP_SIZE"])
            b64_len = 4 * ((comp + 2) // 3)
            expect_rows = (b64_len + n - 1) // n
            assert int(meta["ROWS"]) == expect_rows
            assert len(rows) - 1 == expect_rows
            assert pack.unpack_rows(rows) == raw
            if b64_len % n == 0 and raw_len > 0:
                exact_fill_seen = True
            if prev_rows is not None and expect_rows == prev_rows + 1:
                row_jump_seen = True
            prev_rows = expect_rows
        assert exact_fill_seen, "未覆盖到 chunk 恰好整除边界 (n=%d)" % n
        assert row_jump_seen, "未覆盖到 chunk+1 跨行边界 (n=%d)" % n


def test_a1_4_meta_fields_complete():
    rows = pack.pack_bytes(b"abc", "m.bin", task="T", ds="20261124",
                           note="nn", part="1/2", n=8)
    meta = pack.read_meta(rows[0][1])
    for key in ("ALGO", "ENC", "N", "ORIG", "ORIG_SIZE", "COMP_SIZE",
                "ROWS", "TASK", "DS", "TS", "NOTE", "PART"):
        assert key in meta, key
    assert meta["ENC"] == "base64"
    assert meta["ALGO"] == "lzma"
    assert meta["TASK"] == "T"
    assert meta["PART"] == "1/2"
    assert meta["ORIG"] == "m.bin"
    # 不传 task/ds/note 时这些可选字段不出现
    meta2 = pack.read_meta(pack.pack_bytes(b"abc", "m2.bin", n=8)[0][1])
    for key in ("TASK", "DS", "NOTE"):
        assert key not in meta2, key


def test_a1_4_rows_to_csv_text_and_parse_back():
    raw = b"csv round trip" * 10
    rows = pack.pack_bytes(raw, "csv.bin", n=16)
    text = pack.rows_to_csv_text(rows)
    assert text.splitlines()[0] == "xh,content"
    # CSV 文本写盘后走 unpack_rows 等价路径：直接重解析行
    import csv as _csv
    import io as _io
    parsed = []
    for r in _csv.reader(_io.StringIO(text)):
        try:
            parsed.append((int(r[0]), r[1]))
        except (ValueError, IndexError):
            continue                       # 表头
    assert pack.unpack_rows(parsed) == raw


# ==================== A1.5 py3.6 兼容守卫 ====================

def _assert_py36_safe_source(src, label):
    """语法级守卫：f-string（ast.JoinedStr）与 walrus（ast.NamedExpr）一律禁止。

    用 AST 而非文本匹配：文本正则会在本守卫自身的模式串上误报。
    walrus 节点 ast.NamedExpr 自 py3.8 才存在：py3.6 的 ast 模块没有该
    属性，getattr 取不到时跳过 walrus 断言——py3.6 语法层 walrus 本就是
    SyntaxError（ast.parse 直接失败），跳过与检测覆盖严格等价
    （弹回轮次 #1：真 Python 3.6.8 实测 AttributeError 修复）。
    """
    tree = ast.parse(src, label)
    named_expr = getattr(ast, "NamedExpr", None)
    for node in ast.walk(tree):
        assert not isinstance(node, ast.JoinedStr), \
            label + ": f-string not allowed (py3.6)"
        if named_expr is not None:
            assert not isinstance(node, named_expr), \
                label + ": walrus not allowed (py3.6)"


def test_a1_5_pack_module_no_fstring_walrus():
    src = inspect.getsource(pack)
    _assert_py36_safe_source(src, "pack.py")


def test_a1_5_test_module_no_fstring_walrus():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "test_pack.py"), "r", encoding="utf-8") as f:
        src = f.read()
    _assert_py36_safe_source(src, "test_pack.py")


def test_a1_5_zero_third_party_imports():
    """核心零第三方依赖：pack.py 顶层只允许标准库 / vools.encoding 导入。"""
    src = inspect.getsource(pack)
    tops = re.findall(r"^(?:import|from)\s+([A-Za-z0-9_.]+)", src, re.M)
    allowed_std = {
        "base64", "bz2", "csv", "gzip", "hashlib", "io", "lzma", "math",
        "os", "re", "time", "zipfile", "urllib.parse",
    }
    for mod in tops:
        assert mod in allowed_std or mod == "vools.encoding", mod
