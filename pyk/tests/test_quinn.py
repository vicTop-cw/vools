# -*- coding: utf-8 -*-
"""quinn API 复刻单测（2026-11-25，22 个 API：A/B/C/D）。

运行口径：
    cd pyk && python -m pytest tests/test_quinn.py -q

无 pyspark / 无本地 Spark 会话时，依赖真 Spark 的用例通过
pytest.importorskip / pytest.skip 跳过；A/C 组用轻量假 DataFrame 仍可验证。
"""
import ast
import inspect
import os
import sys
import types

import pytest

from vools.pyk import quinn
from vools.pyk import patch as pyk_patch

ABC_NAMES = [
    "validate_presence_of_columns", "validate_absence_of_columns",
    "validate_schema", "single_space", "remove_all_whitespace", "anti_trim",
    "remove_non_word_characters", "multi_equals", "exists", "forall",
    "snake_case_col_names", "sort_columns", "column_to_list",
    "two_columns_to_dictionary", "to_list_of_dictionaries",
]
D_COLUMN_NAMES = ["isFalsy", "isTruthy", "isNullOrBlank", "isNotIn", "nullBetween"]


# ---------------------------------------------------------------- 轻量假对象

class FakeField(object):
    def __init__(self, name, data_type, nullable=True):
        self.name = name
        self.dataType = data_type
        self.nullable = nullable


class FakeSchema(object):
    def __init__(self, fields):
        self.fields = fields


class FakeRow(tuple):
    def __new__(cls, values, names):
        obj = super(FakeRow, cls).__new__(cls, list(values))
        obj._names = list(names)
        return obj

    def asDict(self):
        return dict(zip(self._names, list(self)))


class FakeDF(object):
    def __init__(self, columns, rows, types=None, nullable=None):
        self._columns = list(columns)
        self._rows = [list(r) for r in rows]
        self._types = dict(types or {})
        self._nullable = dict(nullable or {})

    @property
    def columns(self):
        return list(self._columns)

    @property
    def schema(self):
        return FakeSchema([
            FakeField(c, self._types.get(c, "string"), self._nullable.get(c, True))
            for c in self._columns])

    def toDF(self, *names):
        remap = dict(zip(self._columns, names))
        types = dict((n, self._types.get(o)) for o, n in remap.items())
        return FakeDF(names, self._rows, types=types)

    def select(self, *cols):
        names = [c if isinstance(c, str) else getattr(c, "_fake_name", str(c))
                 for c in cols]
        idx = [self._columns.index(n) for n in names]
        types = dict((n, self._types.get(n)) for n in names)
        return FakeDF(names, [[r[i] for i in idx] for r in self._rows], types=types)

    def collect(self):
        return [FakeRow(r, self._columns) for r in self._rows]


class FakeExpr(object):
    """假 Column 表达式，支持 & 组合。"""

    def __init__(self, *parts):
        self.parts = parts

    def __and__(self, other):
        return FakeExpr("and", self, other)


class FakeEqColumn(object):
    """只实现 == 的假 Column，用于验证 multi_equals 的组合结构。"""

    def __init__(self, name):
        self._fake_name = name

    def __eq__(self, other):
        return FakeExpr("eq", self._fake_name, other)


@pytest.fixture(scope="module")
def spark():
    """真 Spark 会话；本机无 pyspark / 无法启动时跳过相关用例。"""
    pytest.importorskip("pyspark")
    try:
        from pyspark.sql import SparkSession
        session = (SparkSession.builder.master("local[1]")
                   .appName("vools-pyk-quinn-tests").getOrCreate())
        session.sparkContext.setLogLevel("ERROR")
        # 真驱动探测：createDataFrame 会拉起 Python worker，版本不兼容时抛错。
        session.createDataFrame([(1,)], ["probe"]).collect()
        yield session
        session.stop()
    except Exception as exc:                            # pragma: no cover
        try:
            session.stop()
        except Exception:
            pass
        pytest.skip("本地 Spark 运行时不可用: %s" % exc)


@pytest.fixture
def clean_patch_state():
    """隔离 PATCHED 全局集合，避免假模块测试污染真 Spark 测试。"""
    saved = set(pyk_patch.PATCHED)
    pyk_patch.PATCHED.clear()
    try:
        yield
    finally:
        pyk_patch.PATCHED.clear()
        pyk_patch.PATCHED.update(saved)


# ---------------------------------------------------------------- A 组：校验

def test_a_presence_and_absence():
    df = FakeDF(["a", "b"], [(1, 2)])
    assert quinn.validate_presence_of_columns(df, ["a"]) is None
    with pytest.raises(ValueError) as exc:
        quinn.validate_presence_of_columns(df, ["a", "z"])
    assert "z" in str(exc.value)

    assert quinn.validate_absence_of_columns(df, ["z"]) is None
    with pytest.raises(ValueError) as exc:
        quinn.validate_absence_of_columns(df, ["b", "z"])
    assert "b" in str(exc.value)


def test_a_validate_schema_ignores_nullable():
    df = FakeDF(["a", "b"], [(1, "x")], types={"a": "long", "b": "string"},
                nullable={"a": False})
    required = [FakeField("a", "long", nullable=True),
                FakeField("b", "string", nullable=False)]
    assert quinn.validate_schema(df, required) is None

    with pytest.raises(ValueError):
        quinn.validate_schema(df, [FakeField("a", "long"), FakeField("z", "string")])
    with pytest.raises(ValueError):
        quinn.validate_schema(df, [FakeField("a", "string")])

    class FakeStructType(object):
        fields = required

    assert quinn.validate_schema(df, FakeStructType()) is None


# ---------------------------------------------------------------- B 组：Column 函数

def test_b_multi_equals_structure():
    pred = quinn.multi_equals(7)(FakeEqColumn("a"), FakeEqColumn("b"))
    assert pred.parts[0] == "and"
    assert pred.parts[1].parts == ("eq", "a", 7)
    assert pred.parts[2].parts == ("eq", "b", 7)


def test_b_regex_functions_with_spark(spark):
    from pyspark.sql import functions as F
    df = spark.createDataFrame([
        ("a   b  c",), ("  x  y  ",), ("a,b-c",),
    ], ["s"])
    got = [r[0] for r in df.select(
        quinn.single_space(F.col("s")).alias("v")).collect()]
    assert got == ["a b c", " x y ", "a,b-c"]

    got = [r[0] for r in df.select(
        quinn.remove_all_whitespace(F.col("s")).alias("v")).collect()]
    assert got == ["abc", "xy", "a,b-c"]

    got = [r[0] for r in df.select(
        quinn.anti_trim(F.col("s")).alias("v")).collect()]
    assert got == ["a b c", "  xy  ", "a,b-c"]

    got = [r[0] for r in df.select(
        quinn.remove_non_word_characters(F.col("s")).alias("v")).collect()]
    assert got == ["abc", "xy", "abc"]


def test_b_multi_equals_and_exists_forall_with_spark(spark):
    from pyspark.sql import functions as F
    df = spark.createDataFrame([(1, 1), (1, 2), (2, 2)], ["a", "b"])
    got = [r[0] for r in df.select(quinn.multi_equals(1)(F.col("a"), F.col("b"))).collect()]
    assert got == [True, False, False]

    arr = spark.createDataFrame([([1, 2],), ([3, 4],), ([],)], ["v"])
    got = [r[0] for r in arr.select(quinn.exists(lambda x: x > 2)(F.col("v"))).collect()]
    assert got == [False, True, None]
    got = [r[0] for r in arr.select(quinn.forall(lambda x: x > 2)(F.col("v"))).collect()]
    assert got == [False, True, None]


def test_b_exists_forall_sql_fallback(spark, monkeypatch):
    """模拟 pyspark 2.4：无原生 F.exists/F.forall 时走 SQL 高阶函数。"""
    from pyspark.sql import functions as F

    class NoHof(object):
        def __getattr__(self, name):
            if name in ("exists", "forall"):
                raise AttributeError(name)
            return getattr(F, name)

    monkeypatch.setattr(quinn, "F", NoHof())
    arr = spark.createDataFrame([([1, 2],), ([3, 4],)], ["v"])
    got = [r[0] for r in arr.select(quinn.exists(lambda x: x > 2)(F.col("v"))).collect()]
    assert got == [False, True]
    got = [r[0] for r in arr.select(quinn.forall(lambda x: x > 2)(F.col("v"))).collect()]
    assert got == [False, True]


# ---------------------------------------------------------------- C 组：转换

def test_c_snake_case_and_sort(monkeypatch):
    monkeypatch.setattr(quinn, "F", None)              # 假 DF 只接受字符串列名
    df = FakeDF(["SomeColumn", "another field", "ID", "a-b.c"],
                [(1, 2, 3, 4)])
    renamed = quinn.snake_case_col_names(df)
    assert renamed.columns == ["some_column", "another_field", "id", "a_b_c"]

    assert quinn.sort_columns(df, "asc").columns == [
        "ID", "SomeColumn", "a-b.c", "another field"]
    assert quinn.sort_columns(df, "desc").columns == [
        "another field", "a-b.c", "SomeColumn", "ID"]
    with pytest.raises(ValueError):
        quinn.sort_columns(df, "sideways")


def test_c_column_and_row_converters(monkeypatch):
    monkeypatch.setattr(quinn, "F", None)
    df = FakeDF(["k", "v"], [("a", 1), ("b", 2), ("a", 3)])
    assert quinn.column_to_list(df, "v") == [1, 2, 3]
    assert quinn.two_columns_to_dictionary(df, "k", "v") == {"a": 3, "b": 2}
    assert quinn.to_list_of_dictionaries(df) == [
        {"k": "a", "v": 1}, {"k": "b", "v": 2}, {"k": "a", "v": 3}]


# ---------------------------------------------------------------- D 组：monkey-patch

def test_d_patch_mappings_with_fake_pyspark(monkeypatch, clean_patch_state):
    """无需 pyspark 也能验证 install_patch 的挂载面与幂等。"""
    pyspark = types.ModuleType("pyspark")
    sql = types.ModuleType("pyspark.sql")
    column_mod = types.ModuleType("pyspark.sql.column")
    funcs = types.ModuleType("pyspark.sql.functions")

    class FakeColumn(object):
        pass

    class FakeDataFrame(object):
        pass

    class FakeSparkSession(object):
        pass

    column_mod.Column = FakeColumn
    sql.Column = FakeColumn
    sql.DataFrame = FakeDataFrame
    sql.SparkSession = FakeSparkSession
    sql.functions = funcs
    for name in ("lit", "trim", "coalesce"):
        setattr(funcs, name, lambda *a, **kw: None)
    for name, module in (("pyspark", pyspark), ("pyspark.sql", sql),
                         ("pyspark.sql.column", column_mod),
                         ("pyspark.sql.functions", funcs)):
        monkeypatch.setitem(sys.modules, name, module)

    fake_df_mod = types.ModuleType("vools.pyk.df")
    for name in ("unique_by", "show_ex", "select_ex", "grouping_sets",
                 "order_cols", "to_list", "chunk_df", "insert", "push",
                 "to_excel", "to_parquet", "with_flag_field", "get_missing_dates"):
        setattr(fake_df_mod, name, lambda self, *a, **kw: self)
    fake_core_mod = types.ModuleType("vools.pyk.core")
    for name in ("get_run_ds", "show_"):
        setattr(fake_core_mod, name, lambda self, *a, **kw: self)
    monkeypatch.setitem(sys.modules, "vools.pyk.df", fake_df_mod)
    monkeypatch.setitem(sys.modules, "vools.pyk.core", fake_core_mod)

    pyk_patch.install_patch()
    for name in D_COLUMN_NAMES:
        assert callable(getattr(FakeColumn, name))
    assert callable(getattr(FakeDataFrame, "transform"))
    assert callable(getattr(FakeSparkSession, "create_df"))

    # 幂等：重复安装不抛错，集合不重复计数
    before = set(pyk_patch.PATCHED)
    pyk_patch.install_patch()
    assert set(pyk_patch.PATCHED) == before


def test_d_column_methods_with_spark(spark, clean_patch_state):
    from pyspark.sql import functions as F

    pyk_patch.install_patch()
    df = spark.createDataFrame([(None,), (False,), (True,), ("",), ("  ",), ("x",)], ["v"])
    assert [r[0] for r in df.select(F.col("v").isFalsy()).collect()] == [
        True, True, False, True, True, False]
    assert [r[0] for r in df.select(F.col("v").isTruthy()).collect()] == [
        False, False, True, False, False, True]
    assert [r[0] for r in df.select(F.col("v").isNullOrBlank()).collect()] == [
        True, False, False, True, True, False]
    assert [r[0] for r in df.select(F.col("v").isNotIn(["x"])).collect()] == [
        None, True, True, True, True, False]

    nums = spark.createDataFrame([(None,), (1,), (5,), (10,)], ["n"])
    assert [r[0] for r in nums.select(F.col("n").nullBetween(2, 8)).collect()] == [
        None, False, True, False]
    assert [r[0] for r in nums.select(F.col("n").nullBetween(None, 8)).collect()] == [
        None, True, True, False]


def test_d_dataframe_and_session_helpers_with_spark(spark, clean_patch_state):
    pyk_patch.install_patch()
    created = spark.create_df([(1,), (2,)], ["a"])
    assert created.columns == ["a"]
    assert created.transform(lambda d: d.select("a")).count() == 2


# ---------------------------------------------------------------- 静态/注册门禁

def test_public_api_surface_and_signatures():
    assert quinn.__all__ == ABC_NAMES
    for name in ABC_NAMES:
        assert callable(getattr(quinn, name))

    expected_params = {
        "validate_presence_of_columns": ["df", "col_list"],
        "validate_absence_of_columns": ["df", "col_list"],
        "validate_schema": ["df", "required_schema"],
        "single_space": ["col"],
        "remove_all_whitespace": ["col"],
        "anti_trim": ["col"],
        "remove_non_word_characters": ["col"],
        "multi_equals": ["value"],
        "exists": ["func"],
        "forall": ["func"],
        "snake_case_col_names": ["df"],
        "sort_columns": ["df", "order"],
        "column_to_list": ["df", "col"],
        "two_columns_to_dictionary": ["df", "key", "val"],
        "to_list_of_dictionaries": ["df"],
    }
    for name, params in expected_params.items():
        assert list(inspect.signature(getattr(quinn, name)).parameters) == params


def test_module_registration_from_import():
    from vools.pyk import quinn as imported
    assert imported is quinn

    import vools.pyk as pyk
    assert "quinn" in pyk.__all__
    assert "quinn" in pyk._SUBMODULES


def test_no_third_party_or_py37_syntax_in_sources():
    named_expr = getattr(ast, "NamedExpr", None)   # py3.6 无 NamedExpr；walrus 在 3.6 语法层即 SyntaxError
    for module in (quinn, pyk_patch):
        path = module.__file__
        with open(path, encoding="utf-8") as f:
            source = f.read()
        tree = ast.parse(source, path)
        for node in ast.walk(tree):
            assert not isinstance(node, ast.JoinedStr)       # 禁 f-string
            if named_expr is not None:
                assert not isinstance(node, named_expr)       # 禁 walrus
        clip_literal = "D:/work" + "/Clip"          # 拼接避免检测规则自身误报
        assert "import quinn" not in source
        assert clip_literal not in source
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if isinstance(node.func.value, ast.Name) and node.func.value.id == "sys":
                    assert node.func.attr != "exit"
    quinn_path = os.path.basename(quinn.__file__)
    assert quinn_path == "quinn.py"
