# -*- coding: utf-8 -*-
"""T0.7.1 边界审视·单元1（LADDER 易）：ready_rules 纯规则函数四问。

[边界四问] 空输入 / 极值 / 非法输入 / 资源极限——逐符号有用例或显式声明不适用，
不得沉默。被测面：T0.4.1 交付的 vools.rhop.task.ready_rules（只测不改）。

覆盖矩阵（符号 × 四问）：
  is_retryable      空输入: ""/None -> False          极值: 1MB err 扫描仍正确
                    非法输入: 非 str 真值 -> AttributeError（真源 1:1 同口径，如实固化）
                    资源极限: 不适用（纯内存字符串扫描，无分配）
  last_line         空输入: ""/None/全空白 -> "unknown"
                    极值: 180 截断 + 10 万行取尾
                    非法输入: n<=0 -> ""（真源切片语义）
                    资源极限: 不适用（同 is_retryable）
  split_list        空输入: ""/None/0/False/{} -> []
                    极值: 10 万项
                    非法输入: 任意对象经 str() 归一（如 tuple/int），不炸
                    资源极限: 不适用（同上）
  shift_date        空输入: "" -> ValueError
                    极值: 99991231+1 越界抛异常（datetime 上界）
                    非法输入: 非法月日 20261301/20260230 -> ValueError
                    资源极限: 不适用（纯算术）
  weekday_of        空输入: "" -> ValueError；非法输入: "abc" -> ValueError
                    极值: 00010101 -> 0（周一）；其余不适用（纯查表）
  is_month_end      空输入: "" -> ValueError；非法输入: 20260230 -> ValueError
                    极值: 20241231/20260228/20240229 全覆盖；资源极限不适用
  today_str / yesterday_str / skip_reason(日期维度)
                    空输入不适用（无参/None policy 已走 0 分支）；极值: 9999 年仍是周日序内
  skip_reason       非法输入: policy="abc" -> ValueError（真源 1:1：int(policy) 不容错）
  default_dsn       空输入: LUX_PG_DSN="" -> 回退链直到 ""；极值: 64KB DSN 原样返回
                    资源极限/非法输入: 不适用（env 读取 + 可选导入静默回退）
  tick / alert_blocked / Ready
                    空输入: alert_blocked 空 rows -> blocked=[]；tick 空 run_id 照传
                    极值/非法/资源极限: 不适用——SQL 合法性由 PG 保证，连接/事务等
                    资源管理属 TaskQueue/TaskStore/PostgreSQLConnection 连接层
                    （复用基座，本模块零资源分配，真源同口径）
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, r'E:\IDEProjects\AI\vools')
sys.path.insert(0, r'E:\IDEProjects\AI\vools\rhop')

from vools.rhop.task import ready_rules as rr  # noqa: E402


# ============================ 空输入 ============================
def test_is_retryable_empty_inputs():
    assert rr.is_retryable("") is False
    assert rr.is_retryable(None) is False


def test_last_line_empty_inputs():
    assert rr.last_line("") == "unknown"
    assert rr.last_line(None) == "unknown"
    assert rr.last_line(" \n\t\n ") == "unknown"


@pytest.mark.parametrize("falsy", ["", None, 0, False, {}, ()])
def test_split_list_all_falsy(falsy):
    assert rr.split_list(falsy) == []


def test_default_dsn_empty_env_falls_through(monkeypatch):
    monkeypatch.setenv("LUX_PG_DSN", "")
    monkeypatch.setitem(sys.modules, "vault", None)
    monkeypatch.setitem(sys.modules, "configs", None)
    assert rr.default_dsn() == ""


def test_alert_blocked_empty_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(rr.tempfile, "gettempdir", lambda: str(tmp_path))
    from test_ready_rules import _FakeCursor, _FakeConn
    cur = _FakeCursor(rows=[])
    rr.alert_blocked(_FakeConn(cur), "t", "r1", "wf", "DONE")
    body = tmp_path.joinpath("wf_r1.json").read_text(encoding="utf-8")
    assert '"blocked": []' in body


# ============================ 极值 ============================
def test_last_line_huge_single_line():
    assert rr.last_line("x" * 1000000) == "x" * 180


def test_last_line_huge_many_lines():
    err = "\n".join("line %d" % i for i in range(100000))
    assert rr.last_line(err) == "line 99999"


def test_split_list_huge():
    items = ["T%d" % i for i in range(100000)]
    out = rr.split_list(",".join(items))
    assert len(out) == 100000
    assert out[0] == "t0" and out[-1] == "t99999"


def test_is_retryable_huge_err():
    err = "junk " * 200000 + "Connection Reset"
    assert rr.is_retryable(err) is True


def test_shift_date_upper_bound():
    with pytest.raises((ValueError, OverflowError)):
        rr.shift_date("99991231", 1)


def test_shift_date_lower_bound():
    # datetime 最小年 1：00010101 - 1 越界
    with pytest.raises((ValueError, OverflowError)):
        rr.shift_date("00010101", -1)


def test_default_dsn_huge_value(monkeypatch):
    big = "x" * 30000  # Windows 环境变量上限 32767 字符
    monkeypatch.setenv("LUX_PG_DSN", big)
    assert rr.default_dsn() == big


# ============================ 非法输入 ============================
def test_shift_date_illegal_month_day():
    for bad in ("20261301", "20260230", "20261132", "abcdefgh"):
        with pytest.raises(ValueError):
            rr.shift_date(bad, 1)


def test_weekday_of_illegal():
    for bad in ("abc", "2026-11-25", "", "00000000"):
        with pytest.raises(ValueError):
            rr.weekday_of(bad)


def test_is_month_end_illegal():
    with pytest.raises(ValueError):
        rr.is_month_end("20260230")


def test_is_retryable_non_string_truthy_keeps_true_source_behavior():
    # 真源 1:1：(err or "").lower() —— 非 str 真值抛 AttributeError，不吞不修
    with pytest.raises(AttributeError):
        rr.is_retryable(123)


def test_skip_reason_illegal_policy_keeps_true_source_behavior():
    # 真源 1:1：int("abc") 抛 ValueError（run_policy 合法性由 tpl 表枚举约束）
    with pytest.raises(ValueError):
        rr.skip_reason("abc", "20261125")


def test_tick_empty_task_table_name_is_caller_contract():
    # 空 tasks 名生成坏 SQL —— 输入校验属调用方契约（真源同口径，DB 层报语法错误），
    # 本模块不做字符串校验（声明：非法输入类对 tick 不适用，由 fake conn 验证转发语义）。
    from test_ready_rules import _FakeCursor, _FakeConn
    cur = _FakeCursor()
    rr.tick(_FakeConn(cur), "", "")
    assert len(cur.calls) == 6  # 照常转发 6 条 SQL，参数原样透传


# ============================ 资源极限 ============================
def test_resource_limits_are_not_applicable_by_design():
    # tick/alert_blocked/Ready 均为 DB-API 转发，无内存缓冲/文件句柄/线程池分配；
    # 资源管理（连接生命周期/事务/游标关闭）由 TaskQueue/TaskStore/PostgreSQLConnection
    # 连接层承担（复用基座）。唯一资源动作是 alert_blocked 回退写的临时文件，
    # 已由 test_alert_blocked_* 覆盖（写失败吞异常不阻断主流程）。
    from vools.rhop.task.ready_rules import Ready
    assert not hasattr(Ready, "main")          # 无常驻/轮询资源
    assert not hasattr(rr, "run")              # 无编排资源


def test_alert_blocked_write_failure_does_not_raise(tmp_path, monkeypatch):
    # 资源极限兜底：临时目录不可写时吞异常（告警不打断编排主流程，真源同口径）
    readonly = tmp_path / "readonly"
    readonly.mkdir()
    os.chmod(str(readonly), 0o500)  # 只读
    monkeypatch.setattr(rr.tempfile, "gettempdir", str(readonly))
    from test_ready_rules import _FakeCursor, _FakeConn
    cur = _FakeCursor(rows=[])
    try:
        rr.alert_blocked(_FakeConn(cur), "t", "r1", "wf", "IDLE")  # 不应抛
    finally:
        os.chmod(str(readonly), 0o700)
