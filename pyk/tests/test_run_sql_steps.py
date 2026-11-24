# -*- coding: utf-8 -*-
"""run_sql_steps 假 vDF 轨迹单测（T0.3.2，验收断言 A3.2）。

不连真集群：把记录调用轨迹的假 vDF / 假 vicspark 注入 vools 模块属性，
断言 run_sql_steps 对两段 SQL 的调用轨迹与逐段取数行为。
独立文件，不重复触碰 test_vkit.py（主理人分派口径）。

运行口径：cd pyk && python -m pytest tests/test_run_sql_steps.py
（py3.6 判据命令走清 env runner，见 fist-mbt/.fist-mbt/tmp/py36_check_runner.py）
"""
import ast
import os

import pytest

from vools.pyk import vkit

_PKG_DIR = os.path.dirname(os.path.abspath(vkit.__file__))

SQL1 = "select ds, cnt from ods_a where ds = '20261101'"
SQL2 = "select ds, cnt from ods_b where ds = '20261102'"
COLS = ["step", "ds", "cnt"]


class FakeRow(dict):
    """假 Spark Row：asDict 语义 + dict.get 取列。"""

    def asDict(self):
        return dict(self)


class FakeResult(object):
    def __init__(self, rows):
        self._rows = rows

    def collect(self):
        return self._rows


class FakeVDF(object):
    """假 vDF：记录每段 SQL 调用轨迹，按预置脚本回放行，可指定引爆点。"""

    def __init__(self, script=None, boom_on=None):
        self.calls = []
        self.script = script or {}
        self.boom_on = boom_on

    def __call__(self, sql):
        self.calls.append(sql)
        if self.boom_on is not None and sql == self.boom_on:
            raise RuntimeError("fake cluster unavailable")
        return FakeResult([FakeRow(r) for r in self.script.get(sql, [])])


class FakeVicSpark(object):
    """假 vicspark：记录 sql 调用轨迹，按预置脚本回放行。"""

    def __init__(self, script=None):
        self.calls = []
        self.script = script or {}

    def sql(self, sql):
        self.calls.append(sql)
        return FakeResult([FakeRow(r) for r in self.script.get(sql, [])])


# ==================== A3.2 假 vDF 调用轨迹 ====================

def test_a3_2_two_step_sql_trajectory(monkeypatch):
    """主判据：两段 SQL 的调用轨迹断言（假 vDF，不连真集群）。"""
    import vools
    fake = FakeVDF(script={
        SQL1: [{"ds": "20261101", "cnt": "11"}],
        SQL2: [{"ds": "20261102", "cnt": "22"}],
    })
    monkeypatch.setattr(vools, "vDF", fake, raising=False)
    res = {}
    rows = vkit.run_sql_steps(
        res, [], [("s1", SQL1, None), ("s2", SQL2, None)], COLS)
    # 轨迹：恰好两段 SQL，顺序与 steps 一致
    assert fake.calls == [SQL1, SQL2]
    # 结果：首列写 step 名，按 cols[1:] 从 Row 取值
    assert rows == [
        ["s1", "20261101", "11"],
        ["s2", "20261102", "22"],
    ]
    assert res["step"] == "s2"


def test_a3_2_empty_sql_step_skips_call(monkeypatch):
    """空 SQL 段只推进 res['step'] 不发查询。"""
    import vools
    fake = FakeVDF(script={SQL2: [{"ds": "20261102", "cnt": "22"}]})
    monkeypatch.setattr(vools, "vDF", fake, raising=False)
    res = {}
    rows = vkit.run_sql_steps(
        res, [], [("s1", "", None), ("s2", SQL2, None)], COLS)
    assert fake.calls == [SQL2]          # 轨迹中只有非空段
    assert res["step"] == "s2"
    assert rows == [["s2", "20261102", "22"]]


def test_a3_2_mapper_rows_and_none_skip(monkeypatch):
    """mapper 路径：返回 list 追加，返回 None 跳过该行。"""
    import vools
    fake = FakeVDF(script={
        SQL1: [{"ds": "20261101", "cnt": "11"}, {"ds": "20261101", "cnt": ""}],
    })
    monkeypatch.setattr(vools, "vDF", fake, raising=False)

    def mapper(row):
        if not row.get("cnt"):
            return None
        return [row.get("ds"), int(row.get("cnt"))]

    res = {}
    rows = vkit.run_sql_steps(res, [], [("s1", SQL1, mapper)], COLS)
    assert fake.calls == [SQL1]
    assert rows == [["20261101", 11]]


def test_a3_2_error_isolation_continues(monkeypatch):
    """单段异常不中断后续段：错误行占位，第二段 SQL 照常进轨迹。"""
    import vools
    fake = FakeVDF(
        script={SQL2: [{"ds": "20261102", "cnt": "22"}]},
        boom_on=SQL1,
    )
    monkeypatch.setattr(vools, "vDF", fake, raising=False)
    res = {}
    rows = vkit.run_sql_steps(
        res, [], [("s1", SQL1, None), ("s2", SQL2, None)], COLS)
    # 两段 SQL 都被调用（异常段不阻断轨迹）
    assert fake.calls == [SQL1, SQL2]
    # 错误行：首列 step 名 + '-' 占位 + 压缩后的异常文本
    assert rows[0][0] == "s1"
    assert rows[0][1] == "-"
    assert "fake cluster unavailable" in rows[0][2]
    # 后续段正常取数
    assert rows[1] == ["s2", "20261102", "22"]
    assert res["step"] == "s2"


def test_a3_2_vicspark_preferred_over_vdf(monkeypatch):
    """vools.vicspark 存在时优先走 sp.sql，vDF 不被调用。"""
    import vools
    sp = FakeVicSpark(script={SQL1: [{"ds": "20261101", "cnt": "11"}]})
    fake = FakeVDF(script={SQL1: [{"ds": "20261101", "cnt": "11"}]})
    monkeypatch.setattr(vools, "vicspark", sp, raising=False)
    monkeypatch.setattr(vools, "vDF", fake, raising=False)
    res = {}
    rows = vkit.run_sql_steps(res, [], [("s1", SQL1, None)], COLS)
    assert sp.calls == [SQL1]
    assert fake.calls == []              # vDF 未被触碰
    assert rows == [["s1", "20261101", "11"]]


# ==================== py3.6 兼容守卫（getattr 降级模板，弹回#1 沿用） ====================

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


def test_py36_safe_vkit_and_test_sources():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(_PKG_DIR, "vkit.py"), "r", encoding="utf-8") as f:
        _assert_py36_safe_source(f.read(), "vkit.py")
    with open(os.path.join(here, "test_run_sql_steps.py"),
              "r", encoding="utf-8") as f:
        _assert_py36_safe_source(f.read(), "test_run_sql_steps.py")
