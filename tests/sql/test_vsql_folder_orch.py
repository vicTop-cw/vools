# -*- coding: utf-8 -*-
"""G8 系列 — 工程级段序 DAG 测试（PLAN_FOLDER_ORCH，2026-12-09 补齐）。

金样：`tests/golden/project/`（复制自 vsql-mbt `tests/golden/project/`，
零漂移复制——文件计数 84/84 + 逐文件 MD5 一致，2026-12-09 落）。

语义一致性：`.dag.txt` 期望文件是 **vsql-mbt 侧 build 的输出**——本仓
render_dag_text 与其逐行比对即为「与 vsql-mbt 语义一致的规范化比对」。
build_project 全链纯内存不落盘，测试直接对金样目录跑（只读）。

契约锚（SYNTAX vsql_syntax.md §113）：range 形态 `--@loop <名> in A..B`
为 **vsql-mbt 私有扩展，仅 mbt 支持**——本仓 parser fail-closed 报错是
契约内行为（与 12-03 修的「@loop 行尾参数静默丢弃」同域：宁可报错不可
静默吞参数）。303/306/308 金样即该形态的报错契约锚。
"""
import os

import pytest

from vools.sql.vsql.project import (
    build_project,
    dag_to_dict,
    render_dag_text,
    scan_project,
)

GOLDEN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "golden", "project")

# 有 .dag.txt 期望且本仓支持的金样（render_dag_text 逐行对齐 vsql-mbt）
MATCH_GOLDENS = ["301_linear_chain", "305_seg_list", "307_redundant", "315_block"]
# range @loop 形态金样（SYNTAX §113：vsql-mbt 私有扩展，本仓 fail-closed）
RANGE_LOOP_GOLDENS = ["303_bare_file", "306_loop_target", "308_only"]


def _golden(name):
    d = os.path.join(GOLDEN, name)
    assert os.path.isdir(d), "金样缺失: %s" % d
    return d


def _dag_txt(name):
    p = os.path.join(GOLDEN, name + ".dag.txt")
    assert os.path.isfile(p), "金样期望缺失: %s" % p
    with open(p, "r", encoding="utf-8") as f:
        return f.read().strip()


# ---------------------------------------------------------------------------
# DAG 文本对齐（语义一致性核心验收）
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", MATCH_GOLDENS)
def test_g8_dag_text_matches_mbt_golden(name):
    """金样 build → render_dag_text 与 vsql-mbt 的 .dag.txt 逐行一致。"""
    graph = build_project(_golden(name))
    actual = render_dag_text(graph).strip()
    assert actual == _dag_txt(name), (
        "%s 与 vsql-mbt 语义不一致:\nexpected:\n%s\nactual:\n%s"
        % (name, _dag_txt(name), actual))


# ---------------------------------------------------------------------------
# scan / dict 形态
# ---------------------------------------------------------------------------

def test_g8_scan_project_finds_files():
    """scan_project 按路径序发现金样全部 .vsql。"""
    files = scan_project(_golden("301_linear_chain"))
    assert [rel for rel, _job in files] == ["a.vsql", "b.vsql", "c.vsql"]


def test_g8_dag_to_dict_shape():
    """dag_to_dict 结构：301 线性链 3 节点（a/b/c 各 #1）。"""
    graph = build_project(_golden("301_linear_chain"))
    d = dag_to_dict(graph)
    nodes = d["nodes"] if isinstance(d, dict) and "nodes" in d else d
    entries = nodes if isinstance(nodes, list) else list(nodes.values())
    keys = sorted(n["key"] if isinstance(n, dict) else str(n) for n in entries)
    assert keys == ["a.vsql#1", "b.vsql#1", "c.vsql#1"], keys


def test_g8_dag_line_chain_deps():
    """301 线性链的直接前驱关系（order 边：同文件段 k → k+1 / 跨文件首段）。"""
    text = render_dag_text(build_project(_golden("301_linear_chain")))
    assert "a.vsql#1 deps:" in text
    assert "b.vsql#1 deps: a.vsql#1" in text
    assert "c.vsql#1 deps: b.vsql#1" in text


# ---------------------------------------------------------------------------
# range @loop fail-closed 契约锚（SYNTAX §113）
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", RANGE_LOOP_GOLDENS)
def test_g8_range_loop_fails_closed(name):
    """303/306/308 用 range 形态 @loop（SYNTAX §113 私有扩展）→
    本仓 fail-closed 报 `@loop 语法错`，不静默吞、不硬造 DAG。"""
    with pytest.raises(Exception) as excinfo:
        build_project(_golden(name))
    assert "@loop 语法错" in str(excinfo.value), (
        "%s 的 range @loop 应 fail-closed 报语法错（SYNTAX §113），实得: %s"
        % (name, str(excinfo.value)[:120]))


# ---------------------------------------------------------------------------
# 309_errors 多文件工程（E_AFTER_SEG fail-closed）
# ---------------------------------------------------------------------------

def test_g8_309_errors_after_seg():
    """309_errors 整目录：b_seg.vsql 的 `--@after a.vsql#9` 引用不存在段 →
    E_AFTER_SEG（fail-closed，不静默吞段引用）。"""
    with pytest.raises(Exception) as excinfo:
        build_project(_golden("309_errors"))
    code = getattr(excinfo.value, "code", "") or str(excinfo.value).split(":")[0]
    assert code == "E_AFTER_SEG", "实得 %r" % (code,)

# ---------------------------------------------------------------------------
# F9 — 变量两级渲染（globals / skip_render 进工程配置与 flow_ctx）
# ---------------------------------------------------------------------------

from vools.sql.vsql.project import parse_project_yaml, make_flow_ctx

_F9_YAML = """dialect: sqlite
globals:
  src_table: db.main_tbl
  env_tag: prod
skip_render: false
"""

_F9_YAML_SKIP = """dialect: sqlite
globals:
  src_table: db.main_tbl
skip_render: true
"""


def test_f9_parse_globals():
    """globals 段解析为 dict（工程级变量底座）。"""
    cfg = parse_project_yaml(_F9_YAML)
    assert cfg["globals"] == {"src_table": "db.main_tbl", "env_tag": "prod"}
    assert cfg["skip_render"] is False


def test_f9_parse_skip_render():
    cfg = parse_project_yaml(_F9_YAML_SKIP)
    assert cfg["skip_render"] is True
    assert cfg["globals"]["src_table"] == "db.main_tbl"


def test_f9_parse_skip_render_false_default():
    assert parse_project_yaml("dialect: sqlite\n")["skip_render"] is False
    assert parse_project_yaml("skip_render: no\n")["skip_render"] is False


def test_f9_build_project_cfg_passthrough(tmp_path):
    """build_project 把 globals/skip_render 挂上 DagGraph。"""
    (tmp_path / "a.vsql").write_text("SELECT 1;\n", encoding="utf-8")
    (tmp_path / "project.yaml").write_text(
        "dialect: sqlite\nglobals:\n  src_table: db.x\nskip_render: false\n",
        encoding="utf-8")
    graph = build_project(str(tmp_path))
    assert graph.globals == {"src_table": "db.x"}
    assert graph.skip_render is False


def test_f9_make_flow_ctx_two_level():
    """两级变量：globals 底座 + 文件级覆盖（工程级 < 文件级）。"""
    graph = build_project(os.path.join(GOLDEN, "301_linear_chain"))
    graph.globals = {"src_table": "db.global_tbl", "only_global": "G"}
    ctx = make_flow_ctx(graph, file_ctx={"src_table": "db.file_tbl"})
    assert ctx["src_table"] == "db.file_tbl", "文件级覆盖同名 globals"
    assert ctx["only_global"] == "G", "未覆盖的 globals 保留"


def test_f9_skip_render_passthrough(tmp_path):
    """skip_render=True → 空 CTX → ${X} 全部透传（骨架不预展开）。"""
    (tmp_path / "a.vsql").write_text(
        "SELECT * FROM ${src_table};\n", encoding="utf-8")
    (tmp_path / "project.yaml").write_text(
        "dialect: sqlite\nglobals:\n  src_table: db.x\nskip_render: true\n",
        encoding="utf-8")
    graph = build_project(str(tmp_path))
    ctx = make_flow_ctx(graph)
    assert dict(ctx) == {}, "skip_render 时 flow_ctx 置空"

    from vools.sql.vsql.runtime import Runtime
    sql = Runtime().render("SELECT * FROM ${src_table};", ctx)
    assert sql == "SELECT * FROM ${src_table};", "占位符透传不渲染"


def test_f9_globals_render(tmp_path):
    """skip_render=False → globals 进 flow_ctx → 渲染替换生效。"""
    (tmp_path / "a.vsql").write_text(
        "SELECT * FROM ${src_table};\n", encoding="utf-8")
    (tmp_path / "project.yaml").write_text(
        "dialect: sqlite\nglobals:\n  src_table: db.x\n",
        encoding="utf-8")
    graph = build_project(str(tmp_path))
    ctx = make_flow_ctx(graph)

    from vools.sql.vsql.runtime import Runtime
    sql = Runtime().render("SELECT * FROM ${src_table};", ctx)
    assert sql == "SELECT * FROM db.x;", "工程级 globals 注入渲染"


# ---------------------------------------------------------------------------
# 工程级产物：emit_plan_db（schema v2 六表）/ emit_task_rows
# ---------------------------------------------------------------------------

import json
import sqlite3


def _plan_db(tmp_path, sample="301_linear_chain"):
    from vools.sql.vsql.project import build_project, emit_plan_db
    root = _golden(sample)
    graph = build_project(root)
    db = str(tmp_path / "plan.db")
    emit_plan_db(graph, db)
    return graph, db


def test_emit_plan_db_schema_v2_six_tables(tmp_path):
    """六表齐备 + plan_meta.version=2 + 表行数与该图节点数一致。"""
    graph, db = _plan_db(tmp_path)
    con = sqlite3.connect(db)
    cur = con.cursor()
    names = [r[0] for r in cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    assert names == ["edges", "files", "loops", "nodes", "plan_meta", "vars"]
    version, dialect, project = cur.execute(
        "SELECT version, dialect, project FROM plan_meta").fetchone()
    assert version == 2
    assert dialect == "sqlite"
    assert project == "301_linear_chain"
    assert cur.execute("SELECT COUNT(*) FROM nodes").fetchone()[0] == len(graph.nodes)
    assert cur.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 3
    # 线性链：两条 order 边（a→b→c）
    assert cur.execute("SELECT COUNT(*) FROM edges").fetchone()[0] == 2
    con.close()


def test_emit_plan_db_batches_and_status(tmp_path):
    """batch 按拓扑分层（0/1/2），status 初始 pending。"""
    _graph, db = _plan_db(tmp_path)
    con = sqlite3.connect(db)
    rows = list(con.execute(
        "SELECT id, batch, status FROM nodes ORDER BY seg_idx"))
    assert [r[1] for r in rows] == [0, 1, 2]
    assert {r[2] for r in rows} == {"pending"}
    con.close()


def test_emit_plan_db_deterministic(tmp_path):
    """同参数两次导出**逐字节一致**（§7 确定性；compiled_at 缺省空串）。"""
    graph, db1 = _plan_db(tmp_path)
    from vools.sql.vsql.project import emit_plan_db
    db2 = str(tmp_path / "plan2.db")
    emit_plan_db(graph, db2)
    assert open(db1, "rb").read() == open(db2, "rb").read()


def test_emit_plan_db_globals_as_global_passthrough(tmp_path):
    """F9 接线闭环：project.yaml globals → vars 表 scope=global 行。"""
    from vools.sql.vsql.project import build_project, emit_plan_db
    root = tmp_path / "proj"
    root.mkdir()
    (root / "project.yaml").write_text(
        "dialect: sqlite\nglobals:\n  src_table: db.main_tbl\n", encoding="utf-8")
    (root / "a.vsql").write_text("SELECT 1;\n", encoding="utf-8")
    graph = build_project(str(root))
    db = str(tmp_path / "plan.db")
    emit_plan_db(graph, db)
    con = sqlite3.connect(db)
    rows = list(con.execute(
        "SELECT name, scope, kind, bound FROM vars ORDER BY name"))
    assert rows == [("src_table", "global", "global_passthrough", "passthrough")]
    con.close()


def test_emit_task_rows_json_and_sqlite(tmp_path):
    """任务行双形态：json 行列表 / sqlite tasks 表，行数=节点数。"""
    from vools.sql.vsql.project import build_project, emit_task_rows
    graph = build_project(_golden("301_linear_chain"))
    tj = tmp_path / "tasks.json"
    emit_task_rows(graph, str(tj))
    rows = json.loads(tj.read_text(encoding="utf-8"))
    assert len(rows) == len(graph.nodes)
    assert rows[0]["task_id"] == "a.vsql#1"
    assert rows[0]["batch"] == 0 and rows[0]["status"] == "pending"
    assert rows[1]["deps"] == "a.vsql#1"
    td = tmp_path / "tasks.db"
    emit_task_rows(graph, str(td))
    con = sqlite3.connect(str(td))
    assert con.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == len(graph.nodes)
    con.close()


# ---------------------------------------------------------------------------
# 对齐 vsql-mbt 12-16 R196-R205（p3 feedback）：sink 结构化透传等四点
# ---------------------------------------------------------------------------

def test_r197_sink_extended_endpoint_passthrough():
    """R197：扩展端点（xlsx 等）不再 E_SINK_UNKNOWN——编译器保留执行元数据。"""
    from vools.sql.vsql.parser import compile_text
    job = compile_text("SELECT 1;\n--@sink xlsx:'o.xlsx' task=T1 batch=10\nSELECT 2;\n")
    # sinks 原文透传（修饰符吸附到其后的段；含扩展端点与扩展键）
    all_sinks = [x for n in job.nodes for x in (getattr(n, "sinks", None) or [])]
    assert any("xlsx" in (s or "") and "task=T1" in (s or "") for s in all_sinks), all_sinks


def test_r197_sink_known_endpoints_still_work():
    """R197 放宽不破坏已知端点：hive/pg/mail/parquet 依旧编译通过。"""
    from vools.sql.vsql.parser import compile_text
    for ep in ("hive", "pg", "mail", "parquet"):
        job = compile_text("SELECT 1;\n--@sink %s:'t'\nSELECT 2;\n" % ep)
        all_sinks = [x for n in job.nodes for x in (getattr(n, "sinks", None) or [])]
        assert all_sinks, ep


def test_r197_sink_named_keys_value_domain_kept():
    """R197 只放宽端点与扩展键；mode/algo 的值域校验保留（fail-closed）。"""
    import pytest as _pytest
    from vools.sql.vsql.parser import compile_text
    with _pytest.raises(Exception) as ei:
        compile_text("SELECT 1;\n--@sink hive:'t' mode=bogus\nSELECT 2;\n")
    assert "E_SINK_MODE" in str(ei.value)


def test_r201_lint_sink_unknown_downgraded_to_warning():
    """R201：未知端点不再 error 级——W_SINK_UNKNOWN_ENDPOINT（warning）。

    触发面 = 段内残留的 --@sink 文本（行中缀不被 parser 消费）：
    正常编译链上修饰符行已被消费，lint 扫不到、不会误报。
    """
    from vools.sql.vsql.parser import compile_text
    from vools.sql.vsql.lint import lint_with_severity
    job = compile_text("SELECT 1; --@sink xlsx:'o.xlsx'\n")
    report = lint_with_severity(job, [], ["sqlite"])
    codes = [f.code for f in report.findings]
    assert "E_SINK_UNKNOWN" not in codes, codes
    assert "W_SINK_UNKNOWN_ENDPOINT" in codes, codes
