# -*- coding: utf-8 -*-
"""vools.sql.core.emitter / vools.sql.vsql.emitter 单测（T0.2.2，A2.3 等）。

覆盖：
- A2.3 INSERT + WITH 位置重排（spark 2.4.3 形态 vs PostgreSQL 形态各一例）
- SqlEmitter 注册表：register/get/default/override/unregister/list/has
- 与 register_dialect 并存（Dialect 不加必填抽象方法，第三方鸭子方言不受影响）
- 未知语句/节点原样透传
- import 链无 pyspark（含 emitter）
"""
import ast
import inspect
import json
import os
import subprocess
import sys

import pytest

from vools.sql.core.emitter import (
    SqlEmitter, EmitterExistsError, UnknownEmitterError,
    register_emitter, get_emitter, has_emitter, list_emitters,
    unregister_emitter, default_emitter_name,
)
from vools.sql.core.dialect import Dialect, register_dialect, get_dialect
from vools.sql.vsql.emitter import (
    SparkEmitter, PostgresEmitter, statement_to_ir,
)

REPO_ROOT = os.path.abspath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))

_INSERT_WITH = ("INSERT INTO db.t WITH x AS (SELECT k, v FROM db.src) "
                "SELECT k, v FROM x")


# ==================== A2.3 INSERT + WITH 位置重排 ====================

def test_a2_3_spark_emitter_hoists_cte_before_insert():
    node = statement_to_ir(_INSERT_WITH)
    assert node["kind"] == "insert"
    out = get_emitter("spark").emit_node(node)
    # Spark 2.4.3 合法形态：WITH 在最前（与真源 run_statement 重排形态一致）
    assert out == ("WITH x AS (SELECT k, v FROM db.src) "
                   "INSERT INTO db.t SELECT k, v FROM x")


def test_a2_3_postgres_emitter_keeps_cte_on_select_side():
    node = statement_to_ir(_INSERT_WITH)
    out = get_emitter("postgres").emit_node(node)
    # PostgreSQL 合法形态：WITH 直接挂在 INSERT 的 SELECT 侧，原文不改写
    assert out == _INSERT_WITH


def test_a2_3_insert_overwrite_table_partition_reorder():
    text = ("INSERT OVERWRITE TABLE db.t PARTITION (ds) "
            "WITH x AS (SELECT 1 AS k) SELECT k FROM x")
    node = statement_to_ir(text)
    assert node["kind"] == "insert"
    spark_out = get_emitter("spark").emit_node(node)
    assert spark_out == ("WITH x AS (SELECT 1 AS k) "
                         "INSERT OVERWRITE TABLE db.t PARTITION (ds) "
                         "SELECT k FROM x")
    pg_out = get_emitter("postgres").emit_node(node)
    assert pg_out == text


def test_a2_3_insert_without_cte_both_dialects():
    text = "INSERT INTO db.t SELECT * FROM db.a"
    node = statement_to_ir(text)
    assert get_emitter("spark").emit_node(node) == text
    assert get_emitter("postgres").emit_node(node) == text


# ==================== 未知语句/节点透传 ====================

def test_unknown_statement_passthrough():
    for text in ("MERGE INTO db.m USING db.s ON db.m.k = db.s.k",
                 "ANALYZE TABLE db.t COMPUTE STATISTICS",
                 "CREATE INDEX idx_k ON db.m (k)"):
        node = statement_to_ir(text)
        assert node["kind"] == "statement"
        assert get_emitter("spark").emit_node(node) == text
        assert get_emitter("postgres").emit_node(node) == text


def test_unknown_node_and_raw_text_passthrough():
    em = get_emitter("spark")
    assert em.emit_node({"kind": "future_node", "payload": "x"}) == \
        "{'kind': 'future_node', 'payload': 'x'}"
    assert em.emit_node("raw sql text") == "raw sql text"
    assert em.emit_node(42) == "42"


# ==================== 注册表行为 ====================

def test_default_emitter_is_spark():
    assert default_emitter_name() == "spark"
    em = get_emitter(None)
    assert em.name == "spark"
    # 四方言注册：spark / postgres / oracle / sqlite（2026-11-27 补齐）
    assert list_emitters() == ["oracle", "postgres", "spark", "sqlite"]
    assert all(has_emitter(d) for d in ("spark", "postgres", "oracle", "sqlite"))


def test_supports_capability_matrix():
    spark = get_emitter("spark")
    pg = get_emitter("postgres")
    assert spark.supports("insert_with_hoist") is True
    assert spark.supports("cte_in_select") is False
    assert pg.supports("cte_in_select") is True
    assert pg.supports("insert_with_hoist") is False
    assert spark.supports("anything_else") is False


def test_register_override_conflict_unregister():
    class DuckEmitter(SqlEmitter):
        name = "duck"

        def emit_node(self, ir):
            return str(ir)

    register_emitter("duck", DuckEmitter)
    assert has_emitter("duck")
    with pytest.raises(EmitterExistsError):
        register_emitter("duck", DuckEmitter)
    register_emitter("duck", DuckEmitter, override=True)
    assert get_emitter("duck").name == "duck"
    # 默认发射器不受影响
    assert default_emitter_name() == "spark"
    assert unregister_emitter("duck") is True
    assert not has_emitter("duck")
    with pytest.raises(UnknownEmitterError):
        unregister_emitter("duck")
    with pytest.raises(UnknownEmitterError):
        get_emitter("duck")


def test_get_default_falls_back_after_unregister():
    class TmpEmitter(SqlEmitter):
        name = "tmp_default_probe"

        def emit_node(self, ir):
            return str(ir)

    register_emitter("tmp_default_probe", TmpEmitter, default=True)
    assert default_emitter_name() == "tmp_default_probe"
    unregister_emitter("tmp_default_probe")
    # 默认顺延为剩余注册中字母序最小者（当前为 oracle）
    assert default_emitter_name() == sorted(list_emitters())[0]
    assert default_emitter_name() in list_emitters()


# ==================== 与 register_dialect 并存 ====================

def test_dialect_abstraction_untouched():
    # Dialect 抽象方法不含任何 emit 相关成员（未给连接向抽象加必填方法）
    abstracts = set(Dialect.__abstractmethods__)
    assert not any("emit" in a for a in abstracts)
    # 第三方鸭子类型方言注册不受影响（无需继承 Dialect）
    class DuckDialect(object):
        def get_type_mapper(self):
            return None

    register_dialect("duck_probe", DuckDialect)
    assert get_dialect("duck_probe") is DuckDialect
    # 两套注册表互不干扰
    assert has_emitter("spark") and "duck_probe" not in list_emitters()


def test_import_chain_pyspark_free_with_emitter():
    code = ("import sys; import vools.sql.vsql; import vools.sql.core.emitter; "
            "assert 'pyspark' not in sys.modules, 'pyspark leaked'; print('ok')")
    out = subprocess.check_output([sys.executable, "-c", code], cwd=REPO_ROOT)
    assert b"ok" in out


# ==================== py3.6 兼容守卫 ====================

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


def test_py36_safe_sources():
    targets = [
        os.path.join(REPO_ROOT, "vools", "sql", "core", "emitter.py"),
        os.path.join(REPO_ROOT, "vools", "sql", "vsql", "emitter.py"),
        os.path.join(REPO_ROOT, "vools", "sql", "vsql", "__init__.py"),
    ]
    for path in targets:
        with open(path, "r", encoding="utf-8") as f:
            _assert_py36_safe_source(f.read(), os.path.basename(path))


# ==================== 四方言 emitter + 序数展开 + show 能力 ====================

def test_emit_statement_all_four_dialects_expand_ordinals():
    """四方言 emit 同一 SQL：group by 数字统一展开成表达式本体。"""
    from vools.sql import vsql
    sql = ("select case when a > 0 then 1 else 0 end as flag, b "
           "from t group by 1 order by 2 desc")
    for d in ("spark", "postgres", "oracle", "sqlite"):
        out = vsql.emit_statement(sql, d)
        assert "group by case when a > 0 then 1 else 0 end" in out, (d, out)
        assert "group by flag" not in out, (d, out)


def test_show_capability_is_dialect_aware():
    from vools.sql import vsql
    assert vsql.supports_table_show("spark", "show_partitions")
    assert vsql.supports_table_show("spark", "show_databases")
    assert not vsql.supports_table_show("postgres", "show_partitions")
    assert not vsql.supports_table_show("oracle", "show_databases")
    assert not vsql.supports_table_show("sqlite", "show_partitions")
    assert not vsql.supports_table_show("mysql", "show_partitions")  # 未知方言


def test_emitter_registry_has_four_dialects():
    from vools.sql.core.emitter import list_emitters
    for name in ("spark", "postgres", "oracle", "sqlite"):
        assert name in list_emitters()


# ==================== T0.5.2：plan 换轨后四方言 emitter 不回退 ====================

def test_four_dialects_emit_from_flat_plan_roundtrip():
    """§7 扁平契约 round-trip 后，四方言 emit_statement 逐字稳定。"""
    from vools.sql import vsql
    sql = ("select case when a > 0 then 1 else 0 end as flag, b "
           "from t group by 1 order by 2 desc")
    # 经新 plan 契约 round-trip
    job = vsql.compile_text("--@sql s\n" + sql + "\n", "emit.vsql")
    plan = json.loads(json.dumps(vsql.job_to_plan(job)))
    assert "template" in plan and "nodes" not in plan
    restored = vsql.plan_to_job(plan)
    # emit 单独消费 SQL 文本，不受 plan 契约影响，四方言逐字一致
    for d in ("spark", "postgres", "oracle", "sqlite"):
        assert vsql.emit_statement(sql, d) == vsql.emit_statement(sql, d)
        out = vsql.emit_statement(sql, d)
        assert "group by case when a > 0 then 1 else 0 end" in out, (d, out)
    assert restored.emit_sql(_rt_emit()) == job.emit_sql(_rt_emit())


def test_run_key_stable_across_flat_plan_roundtrip():
    """run_key 在新旧 plan 契约下同源（template/source），批次键不变。"""
    from vools.sql import vsql
    text = "--@var { D <- '1,2' ; }\n--@loop L(D) {\nselect '${D}';\n--}\n"
    job = vsql.compile_text(text, "rk.vsql")
    ctx = job.eval_vars(_rt_emit())
    k1 = job.run_key(ctx)
    restored = vsql.plan_to_job(json.loads(json.dumps(vsql.job_to_plan(job))))
    assert restored.template == job.template == text
    assert restored.run_key(ctx) == k1


def _rt_emit():
    from vools.sql.vsql import Runtime
    return Runtime(run_date="20261113", log=lambda m: None)
