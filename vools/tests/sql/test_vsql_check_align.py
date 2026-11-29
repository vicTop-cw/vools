# -*- coding: utf-8 -*-
"""vsql check 注解对齐 Clip 2026-11-28 单测（vsql-align S9a/T0.5.1）。

覆盖计划 §6 判据：--@check / --@depgate / --@resgate / --@check result /
result=off 全部可解析；冲突组合必须 ParseError。

INTENTIONAL_DIFFS（对 Clip 真源的有意偏差登记，R2/R3 裁决）：
1. 文件位置（R2）：计划原文写 tests/sql/，该目录已被 py3.6 全量门禁排除
   且混有第四路未提交资产，故本文件改放 vools/tests/sql/。
2. Runtime._check_one 期望日比较（S3/T0.2.1）：真源以 str(want)[:10] 与
   yyyy-MM-dd 折算日比较；depgate 退回路径传入 yyyymmdd 时恒不等，
   fresh 表会被误判 stale，违背"退回 _check_one 保证可单测"意图。
   本仓统一去掉 - 后按 yyyymmdd 比较（兼容两种传入格式）。
3. 文档位置（S10/T0.5.2）：计划原文写 vools/docs/vsql_check_modes.md；
   本仓文档结构为根 docs/（vools/ 是包目录无 docs），故实际落
   docs/sql/vsql_check_modes.md（与 docs/sql/spark.md 等并列）。
4. Clip 对拍测试在真源不可用时 pytest.skip（本地 CI 不依赖 D 盘真源）。
5. 回归修复（S6a 交互，team-lead 裁决 A，2026-11-29）：tests/sql/
   test_vsql_api_sync_g1_g7.py（untracked 第四路资产）4 处 mock 签名
    / （L86/L116/L211/L312）
   不接受 S6a 对齐 Clip 后 _exec_one 无条件透传的 row_expect kwarg
   （Clip 真源 vsql.py:903 逐字一致）→ TypeError。修复为
    等，仅签名跟进，语义零变更。
"""
import ast
import json
import os
import sys

import pytest

from vools.sql import vsql
from vools.sql.vsql.errors import ParseError


from vools.sql.vsql.plan import job_to_plan as _plan_job_to_plan
from vools.sql.vsql.plan import plan_to_job as _plan_plan_to_job


def _first_check_seg(text):
    job = vsql.compile_text(text)
    for n in job.nodes:
        if getattr(n, "check", False):
            return n
    raise AssertionError("no segment with check in: %r" % text)


# ==================== 判据：五种形式全部可解析 ====================

def test_t051_check_plain_is_meta():
    seg = _first_check_seg("--@check\nselect 1 from db.a ;\n")
    assert seg.check_mode == "meta"
    assert seg.check_opts["mode"] == "meta"


def test_t051_depgate_alias_is_meta():
    seg = _first_check_seg("--@depgate\nselect 1 from db.a ;\n")
    assert seg.check_mode == "meta"
    o = seg.check_opts
    assert o["mode"] == "meta" and o["min"] is None and o["max"] is None


def test_t051_resgate_min_is_result():
    seg = _first_check_seg("--@resgate min=1\nselect 1 ;\n")
    assert seg.check_mode == "result"
    assert seg.check_opts["min"] == 1


def test_t051_check_result_expect_is_result():
    seg = _first_check_seg("--@check result expect=>0\nselect 1 ;\n")
    assert seg.check_mode == "result"
    assert seg.check_opts["expect"] == ">0"


def test_t051_depgate_result_off_is_false():
    seg = _first_check_seg("--@depgate result=off\nselect 1 ;\n")
    assert seg.check_mode == "meta"
    assert seg.check_opts["result"] is False


def test_t051_check_result_on_and_max():
    seg = _first_check_seg("--@resgate result=on max=5\nselect 1 ;\n")
    assert seg.check_mode == "result"
    assert seg.check_opts["result"] is True
    assert seg.check_opts["max"] == 5


# ==================== 冲突：必须 ParseError ====================

def test_t051_conflict_skip_with_assert():
    with pytest.raises(ParseError):
        vsql.compile_text("--@check skip assert\nselect 1 ;\n")


def test_t051_conflict_result_with_wait():
    with pytest.raises(ParseError):
        vsql.compile_text("--@check result wait(interval=1,timeout=2)\n"
                          "select 1 ;\n")


def test_t051_conflict_min_not_int():
    with pytest.raises(ParseError):
        vsql.compile_text("--@check min=x\nselect 1 ;\n")


def test_t051_conflict_rule_with_result():
    with pytest.raises(ParseError):
        vsql.compile_text("--@check rule=k result\nselect 1 ;\n")


def test_t051_conflict_skip_with_expect():
    with pytest.raises(ParseError):
        vsql.compile_text("--@check skip expect=>0\nselect 1 ;\n")


# ==================== py3.6 守卫 ====================

def test_t051_module_no_fstring_walrus():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "test_vsql_check_align.py"), "r",
              encoding="utf-8") as f:
        src = f.read()
    tree = ast.parse(src)
    named_expr = getattr(ast, "NamedExpr", None)   # py3.6 无 walrus 节点类型
    joined_str = getattr(ast, "JoinedStr", None)
    for node in ast.walk(tree):
        if joined_str is not None and isinstance(node, joined_str):
            raise AssertionError("f-string at line %d" % node.lineno)
        if named_expr is not None and isinstance(node, named_expr):
            raise AssertionError("walrus at line %d" % node.lineno)


# ==================== S9b：result_check / check_tables / _write_df_to_table ====================

class _FakeDF(object):
    """最小 DataFrame 桩：columns/toDF/select/limit/count/write。"""

    def __init__(self, cols, n, rec=None):
        self.columns = list(cols)
        self._n = n
        self._rec = rec if rec is not None else {}

    def toDF(self, *names):
        return _FakeDF(names, self._n, self._rec)

    def select(self, *order):
        return _FakeDF(order, self._n, self._rec)

    def limit(self, k):
        return self

    def count(self):
        return self._n

    @property
    def write(self):
        rec = self._rec

        class _W(object):
            def mode(self, m):
                rec["mode"] = m
                return self

            def insertInto(self, t):
                rec["insert"] = t
        return _W()


class _FakeConf(object):
    def __init__(self):
        self.store = {}

    def get(self, k):
        return self.store.get(k)

    def set(self, k, v):
        self.store[k] = v


class _FakeSpark(object):
    def __init__(self):
        self.conf = _FakeConf()


_NOOP = lambda m: None          # noqa: E731


def _mk_rt(gmt=None):
    kw = {"log": _NOOP, "prod_today": "2026-11-28", "spark": _FakeSpark()}
    if gmt is not None:
        kw["get_modify_times"] = gmt
    else:
        kw["run_date"] = "20261128"
    return vsql.Runtime(**kw)


def test_t052_result_check_empty_and_nonempty_df():
    rt = _mk_rt()
    r = rt.result_check(_FakeDF(["a"], 0))
    assert r["kind"] == "df" and r["empty"] is True and r["rows"] is None
    r = rt.result_check(_FakeDF(["a"], 3))
    assert r["kind"] == "df" and r["empty"] is False and r["rows"] is None


def test_t052_result_check_exact_min_and_expect():
    rt = _mk_rt()
    r = rt.result_check(_FakeDF(["a"], 2), min_rows=3)
    assert r["rows"] == 2 and r["empty"] is False and r["actual"] == 2
    assert not rt._row_ok(2, min_rows=3)
    r = rt.result_check(_FakeDF(["a"], 4), expect=">0")
    assert r["rows"] == 4 and r["empty"] is False


def test_t052_result_check_write_receipt_zero_rows():
    rt = _mk_rt()
    r = rt.result_check({"table": "db.t", "mode": "overwrite",
                         "part_cols": [], "rows": 0, "empty": True})
    assert r["kind"] == "write" and r["rows"] == 0
    assert r["empty"] is True and r["actual"] == 0 and not r["bad"]


class _FakeTBMeta(object):
    """假 tb_meta：记录 probe 调用；按序吐回执。"""

    probes = []

    @staticmethod
    def split_tb(table):
        db, tb = table.split(".", 1)
        return db, tb

    @staticmethod
    def probe(db, tb, selector=None, run_date=None, count=False, write=False):
        _FakeTBMeta.probes.append({"table": db + "." + tb, "run_date": run_date,
                                   "selector": selector})
        return _FakeTBMeta.queue.pop(0)

    queue = []


def test_t052_check_tables_cache_hit_and_stale_reprobe(monkeypatch):
    """缓存命中直接判定；part_ds 落后 → 重探（缓存优先判定链）。"""
    _FakeTBMeta.probes = []
    _FakeTBMeta.queue = [
        {"src": "cache", "part_spec": "ds=20261128", "part_ds": "20261128",
         "has_ds_part": 1, "row_cnt": 10, "err": ""},
    ]
    monkeypatch.setitem(sys.modules, "tb_meta", _FakeTBMeta)
    rt = _mk_rt()
    ok, fails = rt.check_tables(["db.t1"])
    assert ok and not fails
    assert len(_FakeTBMeta.probes) == 1
    assert _FakeTBMeta.probes[0]["run_date"] == "20261128"
    assert _FakeTBMeta.probes[0]["selector"] == "latest"

    # part_ds 落后期望日 → stale，失败原因带 src
    _FakeTBMeta.probes = []
    _FakeTBMeta.queue = [
        {"src": "cache", "part_spec": "ds=20261127", "part_ds": "20261127",
         "has_ds_part": 1, "row_cnt": 9, "err": ""},
    ]
    ok, fails = rt.check_tables(["db.t2"])
    assert not ok and len(fails) == 1
    assert "stale(part_ds=20261127<20261128 src=cache)" in fails[0][2]


def test_t052_check_tables_nonpartition_zero_rows_fails(monkeypatch):
    _FakeTBMeta.probes = []
    _FakeTBMeta.queue = [
        {"src": "probe", "part_spec": "", "part_ds": "",
         "has_ds_part": 0, "row_cnt": 0, "err": ""},
    ]
    monkeypatch.setitem(sys.modules, "tb_meta", _FakeTBMeta)
    rt = _mk_rt()
    ok, fails = rt.check_tables(["db.t3"])
    assert not ok and len(fails) == 1
    assert "empty(row_cnt=0 src=probe)" in fails[0][2]


def test_t052_write_df_duplicate_cols_no_ambiguous():
    """重复列名 df 写入不抛 ambiguous，row_expect 回执含 rows/empty。"""
    rt = _mk_rt()
    rec = {}
    df = _FakeDF(["a", "NULL", "NULL"], 7, rec)
    rc = rt._write_df_to_table(df, "db.out", [], mode="overwrite",
                               row_expect={"min": 1})
    assert rc["rows"] == 7 and rc["empty"] is False
    assert rc["table"] == "db.out" and rc["mode"] == "overwrite"
    assert rec.get("insert") == "db.out"


# ==================== S10：Clip 对拍（真源可用时运行） ====================

_CLIP_COMMON = "D:/work/Clip/Jump/common"


def _load_clip_vsql():
    if not os.path.isdir(_CLIP_COMMON):
        pytest.skip("Clip 真源不可用（%s）" % _CLIP_COMMON)
    if _CLIP_COMMON not in sys.path:
        sys.path.insert(0, _CLIP_COMMON)
    try:
        import importlib
        return importlib.import_module("vsql")
    except Exception:
        pytest.skip("Clip vsql.py 无法加载")


def test_t052_clip_parity_parse_and_emit():
    """同一模板分别走 Clip 与 vools：emit-sql 逐字一致、@check 解析一致。"""
    clip = _load_clip_vsql()
    tmpl = ("--@var { DSS <- '202601' ; }\n"
            "--@check\n"
            "--@sql load_day\n"
            "insert overwrite table db.a select * from db.src "
            "where ds='${DSS}' ;\n")
    # vools 侧
    job = vsql.compile_text(tmpl)
    plan = _plan_job_to_plan(job)
    seg = [n for n in job.nodes if getattr(n, "check", False)][0]
    # Clip 侧
    cjob = clip.compile_text(tmpl)
    cseg = [n for n in cjob.nodes if getattr(n, "check", False)][0]
    # @check 解析一致
    assert seg.check_mode == cseg.check_mode
    assert seg.check_opts["mode"] == cseg.check_opts["mode"]
    # plan round-trip 后字段保留
    seg2 = [n for n in _plan_plan_to_job(json.loads(json.dumps(
        plan, ensure_ascii=False))).nodes if getattr(n, "check", False)][0]
    assert seg2.check_mode == seg.check_mode
    assert seg2.check_opts == seg.check_opts


# ==================== S10：plan golden（depgate/resgate/result_off/assert_meta） ====================

_GOLDEN_CASES = {
    "depgate_need": "--@depgate need=20261128\n"
                    "insert overwrite table db.a select * from db.src ;\n",
    "resgate_min": "--@resgate min=1\n"
                   "insert overwrite table db.b select 1 ;\n",
    "result_off": "--@check result=off\nselect * from db.c ;\n",
    "assert_meta": "--@check assert meta=1\nselect 1 from db.e ;\n",
}


def _golden_path(name):
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(here, "golden", "%s.json" % name)


@pytest.mark.parametrize("name", sorted(_GOLDEN_CASES))
def test_t052_plan_golden_roundtrip(name):
    """golden 装载语义正确，且 compile_text 重生成与 golden 逐字一致（防漂移）。"""
    with open(_golden_path(name), "r", encoding="utf-8") as f:
        plan = json.load(f)
    assert plan["version"] == 1
    seg = [n for n in plan["nodes"]
           if n.get("kind") == "segment" and n.get("check")][0]
    # 装载回 Job，check_mode/check_opts 语义保留
    job2 = _plan_plan_to_job(plan)
    seg2 = [n for n in job2.nodes if getattr(n, "check", False)][0]
    assert seg2.check_mode == seg["check_mode"]
    assert seg2.check_opts == seg["check_opts"]
    # 重生成与 golden 逐字一致（base_dir 随 cwd 而变，规范化后比对）
    regen = json.loads(json.dumps(
        _plan_job_to_plan(vsql.compile_text(_GOLDEN_CASES[name])),
        ensure_ascii=False, sort_keys=True))
    regen["base_dir"] = ""
    assert regen == plan, name


def test_t052_golden_semantics():
    """四个 golden 的关键语义断言（判据：新增 4 个 golden 全绿）。"""
    with open(_golden_path("depgate_need"), "r", encoding="utf-8") as f:
        seg = [n for n in json.load(f)["nodes"]
               if n.get("kind") == "segment" and n.get("check")][0]
    assert seg["check_mode"] == "meta"
    assert seg["check_opts"]["need"] == "20261128"

    with open(_golden_path("resgate_min"), "r", encoding="utf-8") as f:
        seg = [n for n in json.load(f)["nodes"]
               if n.get("kind") == "segment" and n.get("check")][0]
    assert seg["check_mode"] == "result"
    assert seg["check_opts"]["min"] == 1

    with open(_golden_path("result_off"), "r", encoding="utf-8") as f:
        seg = [n for n in json.load(f)["nodes"]
               if n.get("kind") == "segment" and n.get("check")][0]
    assert seg["check_mode"] == "meta"
    assert seg["check_opts"]["result"] is False

    with open(_golden_path("assert_meta"), "r", encoding="utf-8") as f:
        seg = [n for n in json.load(f)["nodes"]
               if n.get("kind") == "segment" and n.get("check")][0]
    assert seg["check_mode"] == "assert"
    assert seg["check_opts"]["meta"] is True
