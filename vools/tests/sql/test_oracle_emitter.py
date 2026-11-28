# -*- coding: utf-8 -*-
"""OracleEmitter 专项单测（vsql 的 Oracle 发射层契约）。

覆盖：
- 注册表：oracle 发射器已注册、可 get、出现在 list_emitters()
- supports 契约：ordinal_as_expression 为 True；cte_hoist / show_partitions /
  show_databases 为 False；未声明的 feature 返回 False 而不抛异常
- supports_table_show 三元组契约（oracle 只声明序数展开）
- 序数展开语义：group by 1 / order by 2 desc 展开成表达式本体，case...end
  的别名不得替代序数（Oracle 不支持按别名引用，必须落到表达式本体）
- 无 WITH 提升：INSERT ... WITH 保持原文
"""
import pytest

from vools.sql.core.emitter import (
    get_emitter, has_emitter, list_emitters, default_emitter_name,
)
from vools.sql.vsql import emit_statement, supports_table_show
from vools.sql.vsql.emitter import (
    OracleEmitter, SparkEmitter, PostgresEmitter, statement_to_ir,
)


# group by 1 指向 case...end 表达式列，order by 2 desc 指向 count(*) 列
_ORDINAL_SAMPLE = ("select case when a > 1 then 'hi' else 'lo' end as flag, "
                   "count(*) as cnt from t group by 1 order by 2 desc")
_CASE_BODY = "case when a > 1 then 'hi' else 'lo' end"

_SIMPLE_ORDINAL = "select a, count(*) as cnt from t group by 1 order by 2 desc"

_INSERT_WITH = "INSERT INTO t WITH x AS (SELECT 1 AS k) SELECT k FROM x"

_WITH_SELECT = ("with c as (select a from s) "
                "select a, count(*) from c group by 1 order by 2")


# ==================== 注册表 ====================

def test_oracle_emitter_registered():
    """oracle 发射器已按 name 注册，且类型为 OracleEmitter。"""
    assert has_emitter("oracle") is True
    emitter = get_emitter("oracle")
    assert isinstance(emitter, OracleEmitter)
    assert emitter.name == "oracle"


def test_oracle_emitter_listed():
    """oracle 出现在发射器清单里，且四方言并存。

    注意：默认发射器由注册/注销顺序决定（core.emitter 的 _DEFAULT_NAME），
    注册表用例已另有覆盖，此处不对默认名做断言，避免测试顺序耦合。
    """
    names = list_emitters()
    assert "oracle" in names
    assert names == ["oracle", "postgres", "spark", "sqlite"]


def test_oracle_emitter_coexists_with_other_dialects():
    """四方言发射器并存，互不覆盖。"""
    names = list_emitters()
    for name in ("oracle", "postgres", "spark", "sqlite"):
        assert name in names
        assert get_emitter(name).name == name


# ==================== supports 契约 ====================

def test_oracle_supports_ordinal_as_expression():
    """Oracle 需要把 group by/order by 的数字序数展开成表达式本体。"""
    assert get_emitter("oracle").supports("ordinal_as_expression") is True


def test_oracle_declines_cte_hoist():
    """Oracle 不做 WITH 提升。"""
    assert get_emitter("oracle").supports("cte_hoist") is False


def test_oracle_declines_table_show_features():
    """Oracle 不声明 SHOW PARTITIONS / SHOW DATABASES 能力。"""
    emitter = get_emitter("oracle")
    assert emitter.supports("show_partitions") is False
    assert emitter.supports("show_databases") is False


def test_oracle_unknown_feature_returns_false():
    """未声明的 feature 返回 False，不抛异常。"""
    assert get_emitter("oracle").supports("no_such_feature") is False


def test_supports_table_show_oracle_contract():
    """supports_table_show 三元组：只声明 ordinal_as_expression。"""
    assert supports_table_show("oracle", "ordinal_as_expression") is True
    assert supports_table_show("oracle", "show_partitions") is False
    assert supports_table_show("oracle", "show_databases") is False


def test_supports_table_show_oracle_differs_from_spark():
    """与 spark 的能力差异：spark 支持 show 能力，oracle 不支持。"""
    assert supports_table_show("spark", "show_partitions") is True
    assert supports_table_show("oracle", "show_partitions") is False


# ==================== 序数展开语义 ====================

def test_oracle_group_by_ordinal_expands_to_expression_body():
    """group by 1 展开成 SELECT 的表达式本体。"""
    out = emit_statement(_SIMPLE_ORDINAL, dialect="oracle")
    assert out == "select a, count(*) as cnt from t group by a order by count(*) desc"


def test_oracle_group_by_case_ordinal_not_replaced_by_alias():
    """case...end as flag 的 group by 1 必须展开成 case 本体，不能用别名 flag。"""
    out = emit_statement(_ORDINAL_SAMPLE, dialect="oracle")
    assert "group by %s" % _CASE_BODY in out
    assert "group by flag" not in out
    # 别名本身仍需保留在 SELECT 列表里
    assert "as flag" in out


def test_oracle_order_by_ordinal_expands_with_direction():
    """order by 2 desc 展开为 order by count(*) desc，排序方向保留。"""
    out = emit_statement(_ORDINAL_SAMPLE, dialect="oracle")
    assert "order by count(*) desc" in out
    assert "order by 2" not in out


def test_oracle_ordinal_expansion_matches_postgres():
    """Oracle 与 PostgreSQL 同属"序数展开到表达式"族，输出应一致。"""
    assert emit_statement(_ORDINAL_SAMPLE, dialect="oracle") == \
        emit_statement(_ORDINAL_SAMPLE, dialect="postgres")


def test_oracle_ordinal_in_with_select():
    """WITH 子句后的 SELECT 里的序数同样被展开。"""
    out = emit_statement(_WITH_SELECT, dialect="oracle")
    assert out == ("with c as (select a from s) "
                   "select a, count(*) from c group by a order by count(*)")


def test_oracle_emit_is_idempotent_after_expansion():
    """已展开的语句再次发射不应再变化（无残留数字序数）。"""
    once = emit_statement(_ORDINAL_SAMPLE, dialect="oracle")
    twice = emit_statement(once, dialect="oracle")
    assert twice == once


# ==================== WITH 位置 ====================

def test_oracle_insert_with_kept_as_is():
    """Oracle 分支不做 WITH 提升，INSERT ... WITH 保持原文。"""
    assert emit_statement(_INSERT_WITH, dialect="oracle") == _INSERT_WITH


def test_oracle_cte_hoist_flag_differs_from_spark():
    """WITH 提升能力位：spark 声明支持，oracle 不声明——确保能力位真实生效。"""
    assert get_emitter("spark").supports("cte_hoist") is True
    assert get_emitter("oracle").supports("cte_hoist") is False


def test_oracle_emitter_instance_callable():
    """直接走 emitter 实例的 emit_node 路径，序数展开同样正确。"""
    emitter = get_emitter("oracle")
    assert isinstance(emitter, OracleEmitter)
    assert not isinstance(emitter, (SparkEmitter, PostgresEmitter))
    node = statement_to_ir(_SIMPLE_ORDINAL)
    out = emitter.emit_node(node)
    assert out == "select a, count(*) as cnt from t group by a order by count(*) desc"
