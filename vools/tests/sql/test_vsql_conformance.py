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

from vools.sql.vsql import compile_file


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
# 归因（2026-12-03 裁定，见计划 §9-D5/D7/D8 与 §11）：以下三类均为 **vsql-mbt
# 自造形态**（违其自家 AGENTS.md R3「不自造语法：现网构件文法语义一律沿用」），
# canonical = 现网（Clip/vools）。**vools 不吸收**，动作在 mbt 侧。
_UNPARSEABLE = {
    # D5 range-loop `--@loop <名> in A..B`（mbt 自造；mbt §4 速查表本就写 paren）
    "09_unknown_annotation.vsql": "D5 range-loop",
    "105_plan_loops.vsql": "D5 range-loop",
    "301_lint_unclosed_loop.vsql": "D5 range-loop",
    "310_lint_multi_errors.vsql": "D5 range-loop",
    "311_lint_loop_ok.vsql": "D5 range-loop",
    "418_preflight_unclosed_loop.vsql": "D5 range-loop",
    # mbt loop 体**无 `{`**（`--@endloop` 收尾）——canonical = `{ … --}`（Clip/vools +
    # mbt 自家 AGENTS §4）。外部新增（2026-12-03 10:04），非本仓吸收。
    "105b_plan_loops_paren.vsql": "mbt loop 无 {（--@endloop 收尾）",
    # D8 @save 裸路径（mbt 自造；canonical = dir:'..' / 引号路径）
    "06_save_consumed.vsql": "D8 @save 裸路径",
    "106_plan_saves.vsql": "D8 @save 裸路径+堆叠",
    "121_plan_mixed.vsql": "D8 @save 裸路径",
    "409_pg_save_consumed.vsql": "D8 @save 裸路径",
    "414_pg_save_and_check.vsql": "D8 @save 裸路径",
    # D7 @sql 片段内联（mbt 自造；canonical = 段命名）
    "07_sql_inline.vsql": "D7 @sql 片段内联",
    "08_fragment_vars.vsql": "D7 @sql 片段内联",
    "407_pg_fragment.vsql": "D7 @sql 片段内联",
    # 其它（错误金样 / @var 形态）
    "417_preflight_scan_error.vsql": "@var 形态（错误金样）",
}

_PARSE_RATE_FLOOR = 65            # 实测基线 65/80；跌破即红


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
        assert len(_UNPARSEABLE) == 16, (
            "allowlist 规模变化需同步说明：%d != 16" % len(_UNPARSEABLE))
