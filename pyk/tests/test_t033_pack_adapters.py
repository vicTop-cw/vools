# -*- coding: utf-8 -*-
"""阶段C-3（clip-api-dispatch T0.3.3）：pyk.pack_adapters 落位行为门禁。

覆盖：公开面与签名逐参、协议默认值转发 core 真值、import 期不拉 pyspark /
不要求 core 已就位、py3.6 守卫、df<->协议行往返（读侧用假 df，无需 pyspark）、
链式多文件协议、边界四问、真 Spark 2.4.3 冒烟（``test_spark_24_real_probe``
必须实证跑通，不得假 skip）、quinn 22 API 不回归。

真 Spark 冒烟的判定口径（计划 §6.1 / §4.2）：
  * pyspark **已安装** -> 真起 SparkSession local[1] 跑 ``select 1``，任何异常
    一律 FAIL（不 skip、不吞异常）；
  * pyspark **未安装** -> 才 skip，且 skip reason 必须附**原始异常文本**。
"""
import ast
import inspect
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "pyk"))
sys.path.insert(0, REPO)

from vools.pyk import pack_adapters        # noqa: E402
from vools.pyk import quinn                # noqa: E402


# ---------------- pyspark 可用性（未安装才 skip，且附原始异常文本） ----------------

try:
    import pyspark  # noqa: F401
    _PYSPARK_MISSING = None
except Exception as _exc:      # noqa: BLE001
    _PYSPARK_MISSING = "%s: %s" % (type(_exc).__name__, _exc)

_SKIP_REASON = ("pyspark 未安装（原始异常文本）：" + _PYSPARK_MISSING
                if _PYSPARK_MISSING else "")


# ==================== 公开面与签名 ====================

EXPECTED_ALL = [
    "protocol_defaults",
    "has_spark",
    "rows_to_dataframe",
    "dataframe_to_rows",
    "pack_file_to_dataframe",
    "pack_files_to_dataframe",
    "restore_dataframe",
]

EXPECTED_SIGS = {
    "protocol_defaults": [],
    "has_spark": [],
    "rows_to_dataframe": [("rows", "POSITIONAL_OR_KEYWORD", None),
                          ("spark", "POSITIONAL_OR_KEYWORD", "None")],
    "dataframe_to_rows": [("df", "POSITIONAL_OR_KEYWORD", None)],
    "pack_file_to_dataframe": [("file", "POSITIONAL_OR_KEYWORD", None),
                               ("spark", "POSITIONAL_OR_KEYWORD", "None"),
                               ("kw", "VAR_KEYWORD", None)],
    "pack_files_to_dataframe": [("files", "POSITIONAL_OR_KEYWORD", None),
                                ("batch", "POSITIONAL_OR_KEYWORD", "1"),
                                ("spark", "POSITIONAL_OR_KEYWORD", "None"),
                                ("kw", "VAR_KEYWORD", None)],
    "restore_dataframe": [("df", "POSITIONAL_OR_KEYWORD", None),
                          ("target", "POSITIONAL_OR_KEYWORD", None)],
}


def _sig_of(func):
    sig = inspect.signature(func)
    out = []
    for name, p in sig.parameters.items():
        default = None if p.default is inspect.Parameter.empty else repr(p.default)
        out.append((name, str(p.kind), default))
    return out


def test_c3_public_api_surface():
    """公开面：__all__ 恰为 7 个名字，且都可调用。"""
    assert sorted(pack_adapters.__all__) == sorted(EXPECTED_ALL)
    for name in EXPECTED_ALL:
        assert callable(getattr(pack_adapters, name))


@pytest.mark.parametrize("fname", sorted(EXPECTED_SIGS))
def test_c3_signatures(fname):
    """逐符号签名比对：参数名 / 顺序 / kind / default repr。"""
    assert _sig_of(getattr(pack_adapters, fname)) == EXPECTED_SIGS[fname]


def test_c3_protocol_defaults_forward_core():
    """协议默认值转发 core 真值（不复制常量、不造第二套协议）。"""
    from vools.data.pack import ALGO_DEFAULT, N_DEFAULT, MAX_BYTES_DEFAULT
    got = pack_adapters.protocol_defaults()
    assert got == {"algo": ALGO_DEFAULT, "n": N_DEFAULT, "max_bytes": MAX_BYTES_DEFAULT}
    assert got["algo"] == "lzma"
    assert got["n"] == 1024
    assert got["max_bytes"] == 8 * 1024 * 1024


def test_c3_has_spark_matches_importability():
    """has_spark() 与 pyspark 实际可导入性一致。"""
    try:
        import pyspark  # noqa: F401
        expected = True
    except Exception:
        expected = False
    assert pack_adapters.has_spark() is expected


def test_c3_module_does_not_ship_a_second_protocol():
    """只写 df 读写适配：模块**代码**中不得出现协议实现（压缩/切片/meta 构造）。

    判据约束的是实际代码，不是说明文字：模块 docstring 里写「本模块不含
    _compress_bytes / _decode_slices / _build_batch 之类的协议实现」属于自证
    清白的说明，不是实现。故用 AST 扫 Name / Attribute / Import / FunctionDef，
    天然跳过 Constant（docstring 与注释），不放宽判据本身。
    """
    src = open(os.path.join(REPO, "pyk", "vools", "pyk", "pack_adapters.py"),
               "r", encoding="utf-8").read()
    tree = ast.parse(src)
    forbidden = ("_compress_bytes", "_decode_slices", "_build_batch", "b64encode")
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            assert node.id not in forbidden, "模块代码出现协议实现名: " + node.id
        elif isinstance(node, ast.Attribute):
            assert node.attr not in forbidden, "模块代码出现协议实现属性: " + node.attr
        elif isinstance(node, ast.FunctionDef):
            assert node.name not in forbidden, "模块代码定义协议实现: " + node.name
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                assert alias.name not in forbidden, "模块代码导入协议实现: " + alias.name
                assert alias.asname not in forbidden, "模块代码别名协议实现: " + str(alias.asname)
        # gzip/lzma/base64 的压缩调用（代码级；docstring 的 Constant 不算）
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if isinstance(node.func.value, ast.Name) and \
                    node.func.value.id in ("gzip", "lzma", "base64"):
                assert node.func.attr not in ("compress", "b64encode"), \
                    "模块代码调用协议压缩: " + node.func.value.id + "." + node.func.attr
    # 协议入口只允许经由 core vools.data.pack
    assert "vools.data.pack" in src


# ==================== import 期依赖（惰性） ====================

def test_c3_no_heavy_import_at_module_import_time():
    """import 期不拉 pyspark / pandas / core vools.data.pack（AST 静态断言）。"""
    path = os.path.join(REPO, "pyk", "vools", "pyk", "pack_adapters.py")
    with open(path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in tree.body:      # 只扫顶层
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) \
                else [node.module or ""]
            for n in names:
                head = n.split(".")[0]
                assert head not in ("pyspark", "pandas"), "顶层 import 重依赖: " + n
                assert n != "vools.data.pack", "顶层 import core 协议模块: " + n


def test_c3_py36_guard():
    """py3.6 守卫：pack_adapters.py 无 f-string / 海象。"""
    path = os.path.join(REPO, "pyk", "vools", "pyk", "pack_adapters.py")
    with open(path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            pytest.fail("pack_adapters.py 含 f-string（py3.6 禁用）")
        named_expr = getattr(ast, "NamedExpr", None)
        if named_expr is not None and isinstance(node, named_expr):
            pytest.fail("pack_adapters.py 含海象运算符（py3.6 禁用）")


def test_c3_rows_to_dataframe_without_pyspark_raises_clear_error(monkeypatch):
    """缺 pyspark 时 rows_to_dataframe 抛带安装提示的 ImportError（不静默降级）。"""
    monkeypatch.setitem(sys.modules, "pyspark.sql.types", None)
    with pytest.raises(ImportError) as exc:
        pack_adapters.rows_to_dataframe([(0, "META"), (1, "aGk=")])
    assert "pyspark is required" in str(exc.value)


# ==================== 读侧：df -> 协议行 -> 还原（无需 pyspark） ====================

class _FakeRow(object):
    def __init__(self, xh, content):
        self._v = (xh, content)

    def __getitem__(self, i):
        return self._v[i]


class _FakeDf(object):
    """只提供 collect() 的最小 DataFrame 桩（duck typing，不依赖 pyspark）。"""

    def __init__(self, rows):
        self._rows = rows

    def collect(self):
        return [_FakeRow(xh, content) for xh, content in self._rows]


def test_c3_dataframe_to_rows_sorts_and_normalizes():
    """dataframe_to_rows：按 xh 升序，content 为 None 落空串。"""
    rows = pack_adapters.dataframe_to_rows(
        _FakeDf([(2, "b"), (0, "META"), (1, None)]))
    assert rows == [(0, "META"), (1, ""), (2, "b")]


def test_c3_restore_dataframe_single_file_roundtrip(tmp_path):
    """读侧闭环：core 协议行 -> 假 df -> 还原文件，字节一致。"""
    from vools.data.pack import pack_bytes
    payload = b"hello pack adapters\n" * 8
    rows = pack_bytes(payload, name="demo.bin")
    target = str(tmp_path / "out.bin")
    out = pack_adapters.restore_dataframe(_FakeDf(rows), target)
    assert out == target
    with open(target, "rb") as fh:
        assert fh.read() == payload


def test_c3_restore_dataframe_chain_files_roundtrip(tmp_path):
    """链式多文件协议：core pack_files -> 假 df -> 还原到目录，多文件字节一致。"""
    from vools.data.pack import pack_files
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_bytes(b"AAA" * 100)
    (src / "b.txt").write_bytes(b"BBB" * 100)
    batches = pack_files([str(src / "a.txt"), str(src / "b.txt")])
    rows = list(batches[0])
    out_dir = str(tmp_path / "restored")
    written = pack_adapters.restore_dataframe(_FakeDf(rows), out_dir)
    assert isinstance(written, list) and len(written) == 2
    for name, payload in (("a.txt", b"AAA" * 100), ("b.txt", b"BBB" * 100)):
        with open(os.path.join(out_dir, name), "rb") as fh:
            assert fh.read() == payload


# ==================== 边界四问 ====================

def test_c3_empty_input_raises_clear_error(tmp_path):
    """空输入：空 df 还原时 core 明确报错（不是静默产出空文件）。"""
    with pytest.raises(ValueError) as exc:
        pack_adapters.restore_dataframe(_FakeDf([]), str(tmp_path / "x.bin"))
    assert "xh=0" in str(exc.value)


def test_c3_invalid_batch_raises_valueerror(tmp_path):
    """非法输入：batch 越界抛 ValueError（协议层 batch 1 起）。"""
    from vools.data.pack import pack_files
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_bytes(b"x" * 10)
    with pytest.raises(ValueError) as exc:
        pack_adapters.pack_files_to_dataframe([str(src / "a.txt")], batch=99)
    assert "batch=99 out of range" in str(exc.value)


def test_c3_resource_limit_oversize_returns_none(tmp_path):
    """资源极限：压缩后超限且 raises=False 时返回 None（core 语义原样透出）。"""
    src = tmp_path / "big.bin"
    src.write_bytes(b"0" * 5000)
    out = pack_adapters.pack_file_to_dataframe(str(src), max_bytes=16, raises=False)
    assert out is None


def test_c3_maxrows_boundary_n_is_transparent(tmp_path):
    """极值：n=1（每行 1 字符）时协议仍自洽（行数变多但可还原）。"""
    from vools.data.pack import pack_bytes
    payload = b"abcdef"
    rows = pack_bytes(payload, name="tiny.bin", n=1)
    assert len(rows) > 2
    target = str(tmp_path / "tiny.out")
    pack_adapters.restore_dataframe(_FakeDf(rows), target)
    with open(target, "rb") as fh:
        assert fh.read() == payload


# ==================== 真 Spark 2.4.3 冒烟（不得假 skip） ====================

@pytest.fixture(scope="module")
def spark24():
    """真 SparkSession local[1]（本机前置修复：JDK8 / 清 SPARK_HOME / 回环绑定）。"""
    if _PYSPARK_MISSING:
        pytest.skip(_SKIP_REASON)
    import importlib
    import tests._spark_env          # noqa: F401  JDK8 + 清 SPARK_HOME
    # 全量套件里前面的用例可能改过 JAVA_HOME/SPARK_HOME（Spark 2.4 会因此报
    # Py4JError: PythonUtils.getEncryptionEnabled does not exist in the JVM），
    # 这里重放一次环境修复模块，确保 JDK8 前置条件在起 JVM 前生效。
    importlib.reload(tests._spark_env)
    # 本机 hostname 解析到未本地绑定的 IP（10.65.148.63），Spark 2.4 的 driver
    # 会因此报 "Cannot assign requested address"；显式回环绑定规避。
    os.environ.setdefault("SPARK_LOCAL_HOSTNAME", "127.0.0.1")
    from pyspark.sql import SparkSession
    session = (SparkSession.builder
               .master("local[1]")
               .appName("t033-pack-adapters")
               .config("spark.driver.host", "127.0.0.1")
               .config("spark.driver.bindAddress", "127.0.0.1")
               .config("spark.ui.enabled", "false")
               .getOrCreate())
    yield session
    session.stop()


@pytest.mark.skipif(_PYSPARK_MISSING is not None, reason=_SKIP_REASON)
def test_spark_24_real_probe(spark24):
    """真 Spark 冒烟：local[1] 跑 select 1（int 1），失败即 FAIL 不 skip。"""
    df = spark24.sql("select 1 as one")
    rows = df.collect()
    assert len(rows) == 1
    assert rows[0][0] == 1
    assert isinstance(rows[0][0], int)


@pytest.mark.skipif(_PYSPARK_MISSING is not None, reason=_SKIP_REASON)
def test_spark_24_rows_dataframe_roundtrip(spark24):
    """真 Spark：协议行 -> DataFrame -> 协议行，内容与顺序一致。"""
    rows = [(0, "ALGO=lzma;ENC=base64"), (1, "YWJj"), (2, "ZGVm")]
    df = pack_adapters.rows_to_dataframe(rows, spark=spark24)
    assert df.schema.names == ["xh", "content"]
    back = pack_adapters.dataframe_to_rows(df)
    assert back == rows


@pytest.mark.skipif(_PYSPARK_MISSING is not None, reason=_SKIP_REASON)
def test_spark_24_pack_file_to_dataframe_and_restore(spark24, tmp_path):
    """真 Spark：文件 -> 协议 -> DataFrame -> 还原，字节一致（写读两侧闭环）。"""
    src = tmp_path / "spark.bin"
    payload = b"spark 2.4.3 pack adapters payload\n" * 16
    src.write_bytes(payload)
    df = pack_adapters.pack_file_to_dataframe(str(src), spark=spark24)
    assert df.count() > 1
    target = str(tmp_path / "spark.out")
    pack_adapters.restore_dataframe(df, target)
    with open(target, "rb") as fh:
        assert fh.read() == payload


# ==================== quinn 22 API 不回归 ====================

ABC_NAMES = [
    "validate_presence_of_columns", "validate_absence_of_columns", "validate_schema",
    "single_space", "remove_all_whitespace", "anti_trim",
    "remove_non_word_characters", "multi_equals", "exists", "forall",
    "snake_case_col_names", "sort_columns", "column_to_list",
    "two_columns_to_dictionary", "to_list_of_dictionaries",
]
D_COLUMN_NAMES = ["isFalsy", "isTruthy", "isNullOrBlank", "isNotIn", "nullBetween"]


def test_c3_quinn_22_api_surface_intact():
    """quinn 22 API（A/B/C 15 + D 组 7）公开面不回归。"""
    assert quinn.__all__ == ABC_NAMES
    for name in ABC_NAMES:
        assert callable(getattr(quinn, name))
    from vools.pyk import patch as pyk_patch
    src = open(pyk_patch.__file__, "r", encoding="utf-8").read()
    for name in D_COLUMN_NAMES:
        assert name in src, "quinn D 组方法缺失: " + name
    assert "transform" in src
    assert "create_df" in src
