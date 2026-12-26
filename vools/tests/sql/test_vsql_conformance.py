# -*- coding: utf-8 -*-
"""S17 收敛版共享语料门禁（D6 裁定后口径）。

背景（计划 §9-D6）：mbt 金样 `.sql`/`.deps.txt`/`.plan.json` 是 **mbt 自有契约**
（render / 语句级依赖图 / plan），与 vools 的 `emit_sql`/`deps`/`job_to_plan` 是
**两套契约**，逐字节/逐字段对拍不成立。故本门禁收敛为两条**可比**契约：

  ① **语料可解析率**（本文件）：mbt 根金样 `*.vsql`，vools 必须能解析除「已知
     不支持语法」外的全部；任何**新增**不可解析都会红（ratchet）。
  ② **工程 DAG 逐字节**：见 `test_vsql_project_dag.py`（301/305/307/315 + 309）。

缺语料（vsql-mbt 不在本机）时整组 skip。

Python 3.6 兼容：不用 f-string / 海象 / dataclasses。
"""
import glob
import os

import pytest

from vools.sql.vsql import compile_file, build_project, render_dag_text


def _find_golden():
    """向上找 vsql-mbt 的根金样目录（含 100_plan_basic.vsql）。"""
    d = os.path.dirname(os.path.abspath(__file__))
    for _ in range(6):
        cand = os.path.join(d, "vsql-mbt", "tests", "golden")
        if os.path.isfile(os.path.join(cand, "100_plan_basic.vsql")):
            return cand
        d = os.path.dirname(d)
    return None


GOLDEN = os.environ.get("VSQ_MBT_GOLDEN") or _find_golden()

# 已知不可解析的语料（reasons = 未实现/形态差异；ratchet 允许清单）。
# 任何**不在此表**的解析失败都会让 test_no_unexpected_parse_failure 变红。
#
# 归因（2026-12-03 裁定，见计划 §9-D5/D7/D8 与 §11）：以下均为 **vsql-mbt
# 自造形态**（违其自家 AGENTS.md R3「不自造语法：现网构件文法语义一律沿用」），
# canonical = 现网（Clip/vools）。**vools 不吸收**，动作在 mbt 侧。
#
# 2026-12-03 ratchet（T0.6.1）：T0.2.1 补齐 @save 裸路径/堆叠（裁决 C，SYNTAX
# §4.7）与 @include 片段内联（SYNTAX §4.6）后，原 D8（4 例）与 D7（3 例）
# 共 7 个语料已可解析，从 allowlist 移除；可解析率基线 65/80 → 72/81。
# 剩余 9 例：8 例 D5 range-loop / mbt loop 无 `{` + 1 例 @var 错误金样。
_UNPARSEABLE = {
    # D5 range-loop `--@loop <名> in A..B`（mbt 自造；mbt §4 速查表本就写 paren）
    "09_unknown_annotation.vsql": "D5 range-loop",
    "105_plan_loops.vsql": "D5 range-loop",
    "121_plan_mixed.vsql": "D5 range-loop",
    "301_lint_unclosed_loop.vsql": "D5 range-loop",
    "310_lint_multi_errors.vsql": "D5 range-loop",
    "311_lint_loop_ok.vsql": "D5 range-loop",
    "418_preflight_unclosed_loop.vsql": "D5 range-loop",
    # mbt loop 体**无 `{`**（`--@endloop` 收尾）——canonical = `{ … --}`（Clip/vools +
    # mbt 自家 AGENTS §4）。外部新增（2026-12-03 10:04），非本仓吸收。
    "105b_plan_loops_paren.vsql": "mbt loop 无 {（--@endloop 收尾）",
    # 其它（错误金样 / @var 形态）
    "417_preflight_scan_error.vsql": "@var 形态（错误金样）",
    "424_preflight_no_segment.vsql": "仅 depgate、无 SQL 段（悬垂修饰符，Clip 亦拒绝）",
}

_PARSE_RATE_FLOOR = 82            # ratchet：实测 82/92（mbt golden 增长后）；跌破即红
_ALLOWLIST_SIZE = 10              # ratchet：+1（424_preflight_no_segment：悬垂修饰符）


def _vsql_files():
    return sorted(glob.glob(os.path.join(GOLDEN, "*.vsql")))


@pytest.mark.skipif(GOLDEN is None, reason="vsql-mbt 根金样不可用")
class TestCorpusParseRate(object):

    def test_no_unexpected_parse_failure(self):
        """除 allowlist 外，任何语料都必须可解析（防回归 / 防悄悄退化）。"""
        unexpected = []
        for p in _vsql_files():
            name = os.path.basename(p)
            try:
                compile_file(p)
            except Exception as e:                       # noqa: BLE001
                if name not in _UNPARSEABLE:
                    unexpected.append((name, str(e).replace("\n", " ")[:100]))
        assert not unexpected, (
            "新增不可解析金样（需修 vools 或登记 allowlist）：\n"
            + "\n".join("%s: %s" % t for t in unexpected))

    def test_parse_rate_floor(self):
        ok = 0
        for p in _vsql_files():
            try:
                compile_file(p)
                ok += 1
            except Exception:                            # noqa: BLE001
                pass
        assert ok >= _PARSE_RATE_FLOOR, (
            "可解析率跌破基线：%d < %d" % (ok, _PARSE_RATE_FLOOR))

    def test_allowlist_is_documented(self):
        """允许清单每项都要有理由、且规模变化需显式同步。"""
        assert all(bool(r) for r in _UNPARSEABLE.values())
        assert len(_UNPARSEABLE) == _ALLOWLIST_SIZE, (
            "allowlist 规模变化需同步说明：%d != %d"
            % (len(_UNPARSEABLE), _ALLOWLIST_SIZE))


def _find_project_golden():
    """向上找 vsql-mbt 的 project 金样目录（含 301_linear_chain）。"""
    d = os.path.dirname(os.path.abspath(__file__))
    for _ in range(6):
        cand = os.path.join(d, "vsql-mbt", "tests", "golden", "project")
        if os.path.isfile(os.path.join(cand, "301_linear_chain.dag.txt")):
            return cand
        d = os.path.dirname(d)
    return None


PROJECT_GOLDEN = (os.environ.get("VSQ_MBT_PROJECT_GOLDEN")
                  or _find_project_golden())


@pytest.mark.skipif(PROJECT_GOLDEN is None,
                    reason="vsql-mbt project 金样不可用")
class TestProjectDagConformance(object):
    """SYNTAX §8：同一份 vsql，三方解析产出一致 DAG（工程级逐字节对拍）。

    可达性 ratchet：仅对 vools 可解析的 case 强制对拍；不可解析 case
    （D5 range-loop / mbt loop 无 `{`）登记于偏差报告，不伪造通过。
    """

    # vools 当前可解析且有 .dag.txt 金样的 case（ratchet 集合）
    REACHABLE = ("301_linear_chain", "305_seg_list", "307_redundant",
                 "315_block")

    def test_reachable_project_dag_matches_golden(self):
        for case in self.REACHABLE:
            case_dir = os.path.join(PROJECT_GOLDEN, case)
            graph = build_project(case_dir)
            actual = render_dag_text(graph).rstrip("\n")
            with open(os.path.join(PROJECT_GOLDEN, case + ".dag.txt"),
                      encoding="utf-8") as f:
                want = f.read().rstrip("\n")
            assert actual == want, (
                "%s DAG 漂移\n--- actual ---\n%s\n--- want ---\n%s"
                % (case, actual, want))

    def test_plan_json_field_ratchet_is_bounded(self):
        """mbt plan.json 逐字段对拍按可达性 ratchet：产出契约字段集固定，
        不可达的 mbt 私有字段（range 款 start/end）不纳入 vools 硬判据。"""
        from vools.sql import vsql
        plan = vsql.job_to_plan(vsql.compile_text("SELECT 1;\n", "<t>"))
        required = {"version", "template", "vars", "loops", "checks",
                    "statements", "saves", "segments"}
        assert required <= set(plan.keys())
        # range 款 mbt 私有扩展：vools 产 paren 款，loop 记录不含 start/end
        # （按可达性 ratchet 不纳入硬判据，偏差登记于 deviations 报告）。
        assert all("start" not in lp and "end" not in lp
                   for lp in plan["loops"])
