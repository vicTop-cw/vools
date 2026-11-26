# -*- coding: utf-8 -*-
"""阶段C-2（clip-api-dispatch T0.3.2）：pyk.tprobe 落位行为门禁。

覆盖：6 公开函数存在与签名逐参对齐、classify/guess_meaning/_parse_cols 等纯函数
行为、probe 全流程（mock sql_rows / full_table，不连真 Spark/PG）、
probe_to_csv/probe_many 的 email_table 透传、import 期不拉 pyspark、py3.6 守卫。
"""
import ast
import inspect
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "pyk"))

from vools.pyk import tprobe             # noqa: E402
from vools.pyk import vkit                # noqa: E402


# ---------------- 公开面与签名 ----------------

EXPECTED_SIGS = {
    "guess_meaning": [("tb", "POSITIONAL_OR_KEYWORD", None),
                      ("cols", "POSITIONAL_OR_KEYWORD", None)],
    "step_exists": [("tb", "POSITIONAL_OR_KEYWORD", None)],
    "classify": [("counts", "POSITIONAL_OR_KEYWORD", None)],
    "probe": [("tb", "POSITIONAL_OR_KEYWORD", None),
              ("sample_per_part", "POSITIONAL_OR_KEYWORD", "10"),
              ("last_parts", "POSITIONAL_OR_KEYWORD", "3"),
              ("max_parts", "POSITIONAL_OR_KEYWORD", "120"),
              ("profile_n", "POSITIONAL_OR_KEYWORD", "20000"),
              ("join_targets", "POSITIONAL_OR_KEYWORD", "None"),
              ("deep", "POSITIONAL_OR_KEYWORD", "True")],
    "probe_to_csv": [("tb", "POSITIONAL_OR_KEYWORD", None),
                     ("task", "POSITIONAL_OR_KEYWORD", None),
                     ("ds", "POSITIONAL_OR_KEYWORD", None),
                     ("note", "POSITIONAL_OR_KEYWORD", "''"),
                     ("email_table", "POSITIONAL_OR_KEYWORD", "'vic_email1'"),
                     ("kw", "VAR_KEYWORD", None)],
    "probe_many": [("tables", "POSITIONAL_OR_KEYWORD", None),
                   ("task", "POSITIONAL_OR_KEYWORD", None),
                   ("ds", "POSITIONAL_OR_KEYWORD", None),
                   ("note", "POSITIONAL_OR_KEYWORD", "''"),
                   ("email_table", "POSITIONAL_OR_KEYWORD", "'vic_email1'"),
                   ("kw", "VAR_KEYWORD", None)],
}


def _sig_of(func):
    sig = inspect.signature(func)
    out = []
    for name, p in sig.parameters.items():
        default = None if p.default is inspect.Parameter.empty else repr(p.default)
        out.append((name, str(p.kind), default))
    return out


@pytest.mark.parametrize("fname", sorted(EXPECTED_SIGS))
def test_c2_public_signature_aligned_with_clip_reference(fname):
    """6 公开函数签名与真源逐参对齐（名/顺序/kind/default repr）。"""
    assert _sig_of(getattr(tprobe, fname)) == EXPECTED_SIGS[fname]


def test_c2_constants_present():
    assert tprobe.COLS == ["step", "table", "ds", "metric", "value", "detail"]
    assert any(k == "ods_" for k, _ in tprobe.TB_TOKENS)
    assert any(k == "uid" for k, _ in tprobe.COL_HINTS)
    assert "nycindy" in tprobe.SYS_HINTS


# ---------------- 纯函数行为 ----------------

@pytest.mark.parametrize("counts,expect", [
    ([], "无分区（整表单文件）"),
    ([0, 0], "异常：存在 0 行分区"),
    ([100, 100, 100], "固定表（各分区行数基本一致）"),
    ([100, 200, 400], "全量快照（日更全量，逐日累积）"),
    ([100, 110, 120], "缓增全量（增量稳定累加）"),
    ([500, 100, 800], "分区增量表（各分区独立）"),
])
def test_c2_classify_shapes(counts, expect):
    """表形态判定与真源一致。"""
    assert tprobe.classify(counts) == expect


def test_c2_guess_meaning_table_and_columns():
    """表名/字段名规则命中。"""
    tb_guess, col_guess = tprobe.guess_meaning(
        "db.ods_user_daily", ["uid", "loan_no", "unknown_col"])
    assert "ODS 贴源层" in tb_guess and "日更" in tb_guess
    cols = dict(col_guess)
    assert cols["uid"] == "用户标识"
    assert cols["loan_no"] == "借据号"


def test_c2_guess_meaning_sys_hint():
    tb_guess, _ = tprobe.guess_meaning("db.nycindy_t1", [])
    assert "NYCINDY 业务库" in tb_guess


def test_c2_parse_cols_and_partition_cols():
    """DDL 解析：业务列 + 分区列。"""
    ddl = ("CREATE TABLE db.t (a string, b int, PRIMARY KEY (a)) "
           "PARTITIONED BY (ds string)")
    cols, pcols = tprobe._parse_cols(ddl)
    assert cols == ["a", "b"]
    assert pcols == ["ds"]


def test_c2_where_of_and_helpers():
    assert tprobe._where_of("ds=20240101/pt=1") == "ds='20240101' and pt='1'"
    assert tprobe.dd(None) == "-" and tprobe.dd(3) == "3"
    assert tprobe._short({"k": "a\nb"}, 10) == {"k": "a b"}
    assert tprobe._even_pick([1, 2, 3, 4, 5], 3) == [1, 3, 5]
    assert tprobe._even_pick([1, 2], 5) == [1, 2]


# ---------------- probe 全流程（mock sql_rows / full_table） ----------------

_DDL = ("CREATE TABLE db.t (uid string, loan_no string, amt double) "
        "PARTITIONED BY (ds string)")


def _install_fake_sql(monkeypatch, rows_by_prefix):
    """按 SQL 前缀返回预设结果；记录调用轨迹。"""
    calls = []

    def fake_sql_rows(sql):
        calls.append(sql)
        low = sql.lower()
        for prefix, rows in rows_by_prefix.items():
            if low.startswith(prefix):
                return list(rows)
        return []

    monkeypatch.setattr(vkit, "sql_rows", fake_sql_rows)
    monkeypatch.setattr(vkit, "full_table", lambda tb, db=None: "db." + tb.split(".")[-1])
    return calls


def test_c2_probe_flow_with_mock_backend(monkeypatch):
    """probe 全流程：产出五步 rows + meta（mock 查询，不连真集群）。"""
    calls = _install_fake_sql(monkeypatch, {
        "show create table": [{"createtab_stmt": _DDL}],
        "select count(1) as c from db.t where ds=": [{"c": 10}],
        "select count(1) as c from (select *": [{"c": 10}],
        "select count(1) as cnt": [{"cnt": 10, "nn": 10, "nd": 10,
                                     "mx": 5, "mn": 1}],
        "select * from db.t order by rand": [{"uid": "u1", "loan_no": "l1"}],
    })
    rows, meta = tprobe.probe("db.t", sample_per_part=2, profile_n=100)
    assert meta["ok"] is True
    assert meta["steps"] == ["1_exists", "2_sample", "3_shape", "4_meaning", "5_profile"]
    assert meta["exists"] is True
    assert meta["ddl"] == _DDL
    steps = set(r[0] for r in rows)
    assert "1_exists" in steps and "4_meaning" in steps
    # 表头/分区列已解析
    exists_rows = [r for r in rows if r[0] == "1_exists"]
    dicts = dict((r[3], r[4]) for r in exists_rows)
    assert dicts["cols"] == 3
    assert dicts["partition_cols"] == 1
    assert calls, "未发生任何查询"


def test_c2_probe_missing_table_returns_early(monkeypatch):
    """表不存在：只跑第 1 步并返回。"""
    _install_fake_sql(monkeypatch, {"show create table": []})
    rows, meta = tprobe.probe("db.nope")
    assert meta["exists"] is False
    assert meta["steps"] == ["1_exists"]
    assert rows[0][3] == "exists" and rows[0][4] == "N"


def test_c2_probe_to_csv_passes_email_table(monkeypatch):
    """email_table 参数化：透传到 vkit.finish。"""
    _install_fake_sql(monkeypatch, {"show create table": [{"createtab_stmt": _DDL}]})
    seen = {}

    def fake_finish(res, rows, cols, task=None, ds=None, note="", csv_path=None,
                    email_table=None, send_mail=True):
        seen["email_table"] = email_table
        seen["cols"] = cols
        seen["rows"] = rows
        res["csv"] = "fake.csv"
        return res

    monkeypatch.setattr(vkit, "finish", fake_finish)
    res = tprobe.probe_to_csv("db.t", task="t1", ds="20240101",
                               email_table="my_mail_table")
    assert seen["email_table"] == "my_mail_table"
    assert seen["cols"] == tprobe.COLS
    assert res["ok"] is True


def test_c2_probe_many_passes_email_table(monkeypatch):
    """probe_many 同样透传 email_table 并汇总存在数。"""
    _install_fake_sql(monkeypatch, {"show create table": [{"createtab_stmt": _DDL}]})
    seen = {}

    def fake_finish(res, rows, cols, task=None, ds=None, note="", csv_path=None,
                    email_table=None, send_mail=True):
        seen["email_table"] = email_table
        return res

    monkeypatch.setattr(vkit, "finish", fake_finish)
    res = tprobe.probe_many(["db.t", "db.t2"], task="t1", ds="20240101",
                            email_table="another_table")
    assert seen["email_table"] == "another_table"
    assert res["tables"] == 2


def test_c2_no_pyspark_import_at_module_import_time():
    """import 期不拉 pyspark：模块顶层无 pyspark import（AST 静态断言）。"""
    path = os.path.join(REPO, "pyk", "vools", "pyk", "tprobe.py")
    with open(path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in tree.body:   # 只扫顶层
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) \
                else [node.module or ""]
            for n in names:
                assert n.split(".")[0] not in ("pyspark", "pandas"), \
                    "顶层 import 重依赖: " + n
    # vkit / vicspark 只在函数体内引用
    src = open(path, "r", encoding="utf-8").read()
    assert "vools.pyk.vkit" in src
    assert "vicspark" in src


def test_c2_py36_guard():
    """py3.6 守卫：tprobe.py 无 f-string / 海象。"""
    path = os.path.join(REPO, "pyk", "vools", "pyk", "tprobe.py")
    with open(path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            pytest.fail("tprobe.py 含 f-string（py3.6 禁用）")
        named_expr = getattr(ast, "NamedExpr", None)
        if named_expr is not None and isinstance(node, named_expr):
            pytest.fail("tprobe.py 含海象运算符（py3.6 禁用）")
