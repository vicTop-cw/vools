# -*- coding: utf-8 -*-
"""P4 工程级段序 DAG（S16）：build_dag / lift_dag / render_dag_text + 金样对拍。

真源：../vsql-mbt/emit/dag.mbt + PLAN_DAG_MODES §3 + core/config.mbt §13。
本仓范围：docs/PLAN_vsql_align_mbt_v2_20261202.md P4（S16 + S17 的 project 切片）。

Python 3.6 兼容：不用 f-string / 海象 / dataclasses。
"""
import os

import pytest

from vools.sql.vsql import (
    ProjectError, build_dag, build_project, compile_file, compile_text,
    dag_to_dict, lift_dag, node_key, parse_project_yaml, render_dag_text,
    scan_project,
)


# ---------------------------------------------------------------- 金样定位

def _find_golden():
    """向上找 vsql-mbt 的 project 金样目录（跨仓对拍；找不到则跳过）。"""
    d = os.path.dirname(os.path.abspath(__file__))
    for _ in range(6):
        cand = os.path.join(d, "vsql-mbt", "tests", "golden", "project")
        if os.path.isdir(cand):
            return cand
        d = os.path.dirname(d)
    return None


GOLDEN = os.environ.get("VSQ_MBT_PROJECT_GOLDEN") or _find_golden()


def _job(text):
    return compile_text(text, path="<text>")


def _proj(tmp_path, files):
    """把 {name: text} 写到临时工程目录，返回 root。"""
    root = str(tmp_path)
    for name, text in files.items():
        full = os.path.join(root, name)
        parent = os.path.dirname(full)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent)
        with open(full, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return root


def _deps(graph):
    return dict((n.key, n.deps) for n in graph.nodes)


def _warns(graph):
    return [(w.code, w.key) for w in graph.warnings]


# ============================================================ S16 build_dag

class TestBuildDag(object):

    def test_order_edges_within_file(self, tmp_path):
        # 段 = 注解界定的区域（不是 `;`），用 --@sql 切出三段。
        root = _proj(tmp_path, {
            "a.vsql": "SELECT 1;\n--@sql s2\nSELECT 2;\n--@sql s3\nSELECT 3;\n"})
        g = build_project(root)
        assert _deps(g) == {"a.vsql#1": [], "a.vsql#2": ["a.vsql#1"],
                            "a.vsql#3": ["a.vsql#2"]}
        assert g.warnings == []

    def test_bare_file_after_collapses_to_sink(self, tmp_path):
        root = _proj(tmp_path, {
            "a.vsql": "SELECT 0;\n--@sql s2\nSELECT 1;\n",
            "b.vsql": "--@after a.vsql\nSELECT 2;\n"})
        g = build_project(root)
        assert _deps(g)["b.vsql#1"] == ["a.vsql#2"]
        assert _warns(g) == [("W_AFTER_REDUNDANT", "b.vsql#1")]

    def test_seg_list_after_reduces(self, tmp_path):
        root = _proj(tmp_path, {
            "a.vsql": ("SELECT 1;\n--@sql s2\nSELECT 2;\n--@sql s3\nSELECT 3;\n"),
            "b.vsql": "--@after a.vsql#[1,3]\nSELECT 10;\n"})
        g = build_project(root)
        assert _deps(g)["b.vsql#1"] == ["a.vsql#3"]
        assert _warns(g) == [("W_AFTER_REDUNDANT", "b.vsql#1")]

    def test_name_seg_ref(self, tmp_path):
        root = _proj(tmp_path, {
            "a.vsql": "SELECT 1;\n--@sql s2\nSELECT 2;\n",
            "b.vsql": "--@after a.vsql#s2\nSELECT 9;\n"})
        g = build_project(root)
        assert _deps(g)["b.vsql#1"] == ["a.vsql#2"]

    def test_redundant_explicit_edge(self, tmp_path):
        root = _proj(tmp_path, {
            "a.vsql": ("SELECT 1;\n--@after a.vsql#1\nSELECT 2;\n"
                       "--@after a.vsql#1\nSELECT 3;\n")})
        g = build_project(root)
        assert _deps(g) == {"a.vsql#1": [], "a.vsql#2": ["a.vsql#1"],
                            "a.vsql#3": ["a.vsql#2"]}
        assert _warns(g) == [("W_AFTER_REDUNDANT", "a.vsql#3")]

    def test_block_is_single_node(self, tmp_path):
        root = _proj(tmp_path, {
            "a.vsql": "--@block b1 {\nSET x = 1;\nUSE dwh;\n--}\nSELECT 1;\n"})
        g = build_project(root)
        assert _deps(g) == {"a.vsql#1": [], "a.vsql#2": ["a.vsql#1"]}
        assert g.node("a.vsql#1").name == "b1"

    def test_unknown_file_error(self, tmp_path):
        root = _proj(tmp_path, {"b.vsql": "--@after nope.vsql\nSELECT 1;\n"})
        with pytest.raises(ProjectError) as ei:
            build_project(root)
        assert ei.value.code == "E_AFTER_UNKNOWN"

    def test_bad_seg_error_lists_segments(self):
        a = _job("SELECT 1;\n")
        b = _job("--@after a.vsql#9\nSELECT 2;\n")
        with pytest.raises(ProjectError) as ei:
            build_dag([("a.vsql", a), ("b.vsql", b)])
        assert ei.value.code == "E_AFTER_SEG"
        assert "1:a.vsql#1" in ei.value.detail

    def test_cycle_error(self):
        a = _job("--@after b.vsql#1\nSELECT 1;\n")
        b = _job("--@after a.vsql#1\nSELECT 2;\n")
        with pytest.raises(ProjectError) as ei:
            build_dag([("a.vsql", a), ("b.vsql", b)])
        assert ei.value.code == "E_CYCLE"
        assert "E_CYCLE" in str(ei.value)


# ============================================================ --only 提升

class TestLiftDag(object):

    def _chain(self, tmp_path):
        root = _proj(tmp_path, {
            "a.vsql": ("SELECT 1;\n--@sql s2\nSELECT 2;\n"
                       "--@sql s3\nSELECT 3;\n--@sql s4\nSELECT 4;\n")})
        return build_project(root)

    def test_nearest_surviving_ancestor(self, tmp_path):
        g = self._chain(tmp_path)
        lifted = lift_dag(g, ["a.vsql#1", "a.vsql#4"])
        assert [n.key for n in lifted.nodes] == ["a.vsql#1", "a.vsql#4"]
        assert lifted.nodes[1].deps == ["a.vsql#1"]
        assert lifted.warnings == []

    def test_pruned_when_no_ancestor(self, tmp_path):
        g = self._chain(tmp_path)
        lifted = lift_dag(g, ["a.vsql#4"])
        assert lifted.nodes[0].deps == []
        assert _warns(lifted) == [("W_AFTER_PRUNED", "a.vsql#4")]


# ============================================================ 配置文件

class TestProjectYaml(object):

    def test_defaults_when_absent(self, tmp_path):
        root = _proj(tmp_path, {"a.vsql": "SELECT 1;\n"})
        g = build_project(root)
        assert g.dialect == "sqlite"
        assert g.dialects == ["sqlite"]

    def test_parse_dialect_registry_and_lint(self):
        cfg = parse_project_yaml(
            "dialect: pg\n"
            "dialects:\n"
            "  sqlite:\n"
            "    path: ./x.db\n"
            "  pg:\n"
            "    host: h\n"
            "lint:\n"
            "  W_UNCOVERED_DEP: error\n"
            "  E_SQL_DUP: warning\n")
        assert cfg["dialect"] == "pg"
        assert cfg["dialects"] == ["sqlite", "pg"]
        assert cfg["lint_severity"] == [("W_UNCOVERED_DEP", "error"),
                                        ("E_SQL_DUP", "warning")]

    def test_unknown_top_key_ignored(self):
        cfg = parse_project_yaml("whatever: 1\n")
        assert cfg["dialect"] == "sqlite"

    def test_malformed_line_raises(self):
        with pytest.raises(ProjectError) as ei:
            parse_project_yaml("this line has no colon\n")
        assert ei.value.code == "E_RUN_CONFIG"

    def test_dialect_empty_value_raises(self):
        with pytest.raises(ProjectError) as ei:
            parse_project_yaml("dialect:\n")
        assert ei.value.code == "E_RUN_CONFIG"


# ============================================================ 扫描

class TestScan(object):

    def test_scan_sorted_posix(self, tmp_path):
        root = _proj(tmp_path, {"b.vsql": "SELECT 1;\n",
                                "a.vsql": "SELECT 1;\n",
                                "sub/c.vsql": "SELECT 1;\n",
                                "note.txt": "x\n"})
        files = scan_project(root)
        assert [n for n, _ in files] == ["a.vsql", "b.vsql", "sub/c.vsql"]


# ============================================================ 金样对拍（跨仓）

@pytest.mark.skipif(GOLDEN is None, reason="vsql-mbt project 金样语料不可用")
class TestGoldenConformance(object):

    @pytest.mark.parametrize("case", [
        "301_linear_chain", "305_seg_list", "307_redundant", "315_block",
    ])
    def test_project_dag_golden(self, case):
        case_dir = os.path.join(GOLDEN, case)
        graph = build_project(case_dir)
        actual = render_dag_text(graph).rstrip("\n")
        with open(os.path.join(GOLDEN, case + ".dag.txt"), encoding="utf-8") as f:
            want = f.read().rstrip("\n")
        assert actual == want, "\n--- actual ---\n%s\n--- want ---\n%s" % (actual, want)

    def test_golden_309_error_trio(self):
        def load(name):
            return compile_file(os.path.join(GOLDEN, "309_errors", name))
        # 未知文件
        with pytest.raises(ProjectError) as e1:
            build_dag([("b.vsql", load("b_unknown.vsql"))])
        assert e1.value.code == "E_AFTER_UNKNOWN"
        # 段号越界
        with pytest.raises(ProjectError) as e2:
            build_dag([("a.vsql", load("a.vsql")), ("b.vsql", load("b_seg.vsql"))])
        assert e2.value.code == "E_AFTER_SEG"
        # 跨文件环
        ca = _job("--@after b.vsql#1\nSELECT 1;\n")
        cb = _job("--@after a.vsql#1\nSELECT 2;\n")
        with pytest.raises(ProjectError) as e3:
            build_dag([("a.vsql", ca), ("b.vsql", cb)])
        assert e3.value.code == "E_CYCLE"


# ============================================================ 边界/辅助

class TestProjectEdges(object):

    def test_node_key_format(self):
        assert node_key("a.vsql", 3) == "a.vsql#3"

    def test_dag_to_dict_shape(self, tmp_path):
        root = _proj(tmp_path, {"a.vsql": "SELECT 1;\n--@sql s2\nSELECT 2;\n"})
        d = dag_to_dict(build_project(root))
        assert [n["key"] for n in d["nodes"]] == ["a.vsql#1", "a.vsql#2"]
        assert d["nodes"][1]["deps"] == ["a.vsql#1"]
        assert d["nodes"][0]["name"] == ""
        assert d["warnings"] == []

    def test_build_project_reads_yaml_config(self, tmp_path):
        root = _proj(tmp_path, {
            "project.yaml": ("dialect: pg\n"
                             "dialects:\n"
                             "  pg:\n"
                             "    host: h\n"
                             "lint:\n"
                             "  W_UNCOVERED_DEP: error\n"),
            "a.vsql": "SELECT 1;\n"})
        g = build_project(root)
        assert g.dialect == "pg"
        assert "pg" in g.dialects
        assert g.lint_severity == [("W_UNCOVERED_DEP", "error")]

    def test_build_project_dialect_override(self, tmp_path):
        root = _proj(tmp_path, {"a.vsql": "SELECT 1;\n"})
        assert build_project(root, dialect="mysql").dialect == "mysql"

    def test_lift_dag_unknown_key_ignored(self, tmp_path):
        root = _proj(tmp_path, {"a.vsql": "SELECT 1;\n--@sql s2\nSELECT 2;\n"})
        lifted = lift_dag(build_project(root), ["a.vsql#2", "nope#9"])
        assert [n.key for n in lifted.nodes] == ["a.vsql#2"]

    def test_project_error_str_and_code(self):
        e = ProjectError("E_AFTER_UNKNOWN", "b.vsql#1 -> unknown file x.vsql")
        assert e.code == "E_AFTER_UNKNOWN"
        assert str(e).startswith("E_AFTER_UNKNOWN: ")

    # --- T0.5.1：真源 §5.3 语义键 + §5.5 loop 组边（加性，golden 零漂移）

    def test_semantic_key_named_segment_and_block(self, tmp_path):
        root = _proj(tmp_path, {"a.vsql":
            "--@sql s1\nSELECT 1;\n--@block b2 {\nSET x=1;\n--}\n"})
        g = build_project(root)
        sem = dict((n.key, n.semantic_key) for n in g.nodes)
        assert sem["a.vsql#1"] == "s1"
        assert sem["a.vsql#2"] == "b2"
        # 稳定键不变（golden 口径）
        assert sorted(sem) == ["a.vsql#1", "a.vsql#2"]

    def test_semantic_key_loop_instance_numbering(self, tmp_path):
        root = _proj(tmp_path, {"a.vsql":
            "--@sql top\nSELECT 0;\n--@loop L(D) {\nSELECT 1;\n"
            "--@sql b\nSELECT 2;\n--}\n--@sql tail\nSELECT 9;\n"})
        g = build_project(root)
        sem = dict((n.key, n.semantic_key) for n in g.nodes)
        assert sem["a.vsql#1"] == "top"
        assert sem["a.vsql#2"] == "L__1"       # 无名段 + 有名 loop → {名}__N
        assert sem["a.vsql#3"] == "b__2"       # 有名段在 loop 内 → {名}__N
        assert sem["a.vsql#4"] == "tail"

    def test_unnamed_loop_auto_loopN(self, tmp_path):
        root = _proj(tmp_path, {"a.vsql": "--@loop(D) {\nSELECT 1;\n--}\n"})
        g = build_project(root)
        sem = dict((n.key, n.semantic_key) for n in g.nodes)
        assert sem["a.vsql#1"] == "loop1__1"   # 无名 loop 自动 loopN

    def test_loop_group_edges_additive(self, tmp_path):
        root = _proj(tmp_path, {"a.vsql":
            "--@loop L(D) {\nSELECT 1;\n--@sql b\nSELECT 2;\n"
            "SELECT 3;\n--}\n"})
        g = build_project(root)
        assert len(g.loop_groups) == 1
        lg = g.loop_groups[0]
        assert lg["name"] == "L" and lg["var"] == "D"
        assert lg["members"] == ["a.vsql#1", "a.vsql#2"]
        # 组边只标注成员顺序，不进 deps（golden 零漂移）
        assert {"from": "a.vsql#1", "to": "a.vsql#2",
                "kind": "group", "loop": "L"} in g.group_edges
        d = dag_to_dict(g)
        assert d["group_edges"] == g.group_edges
        # order 边仍在 deps
        assert _deps(g)["a.vsql#2"] == ["a.vsql#1"]

    def test_group_edges_do_not_break_golden_text(self, tmp_path):
        root = _proj(tmp_path, {"a.vsql":
            "--@loop L(D) {\nSELECT 1;\n--@sql b\nSELECT 2;\n--}\n"})
        g = build_project(root)
        # 文本视图只看稳定键 + deps，故含 loop 的 DAG 仍确定性
        assert render_dag_text(g) == (
            "a.vsql#1 deps:\n"
            "a.vsql#2 deps: a.vsql#1\n")

    def test_yaml_config_invalid_value_types_ignored(self):
        # lint: 非 error/warning 的级别被忽略；dialects 缩进 >2 跳过
        cfg = parse_project_yaml("lint:\n  W_X: nope\n")
        assert cfg["lint_severity"] == []
