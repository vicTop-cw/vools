# -*- coding: utf-8 -*-
"""ready_rules 测试：tasks_ready/reaper 纯规则面（真源 Clip tasks_ready.py 1:1）。

纯规则函数用直接断言；tick/alert_blocked/Ready 用 fake conn / fake psycopg2，
不依赖真 PG。psycopg2 全程惰性——import vools.rhop.task.ready_rules 本身必须不崩。
"""

import json
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, r'E:\IDEProjects\AI\vools')
sys.path.insert(0, r'E:\IDEProjects\AI\vools\rhop')

from vools.rhop.task import ready_rules as rr  # noqa: E402


# ---------------------------------------------------------------- 常量
def test_active_constant():
    assert rr.ACTIVE == ("PENDING", "LOCKED", "RUNNING", "RETRY_PENDING")


def test_retryable_hints_shape():
    assert all(isinstance(h, str) and h == h.lower() for h in rr.RETRYABLE_HINTS)
    assert "timeout" in rr.RETRYABLE_HINTS


# ---------------------------------------------------------------- is_retryable
def test_is_retryable_empty_and_none():
    assert rr.is_retryable("") is False
    assert rr.is_retryable(None) is False


def test_is_retryable_hits():
    assert rr.is_retryable("OutOfMemory Error at stage 2") is True
    assert rr.is_retryable("Connection RESET by peer") is True
    assert rr.is_retryable("Query TIMED OUT after 30s") is True
    assert rr.is_retryable("FetchFailedException") is True


def test_is_retryable_non_retryable():
    assert rr.is_retryable("syntax error at or near \"from\"") is False
    assert rr.is_retryable("relation \"t\" does not exist") is False


# ---------------------------------------------------------------- last_line
def test_last_line_empty():
    assert rr.last_line("") == "unknown"
    assert rr.last_line(None) == "unknown"
    assert rr.last_line("\n  \n") == "unknown"


def test_last_line_picks_last_nonblank():
    assert rr.last_line("line1\nline2\n\nline3\n") == "line3"


def test_last_line_truncates():
    long = "x" * 500
    assert rr.last_line(long) == "x" * 180
    assert rr.last_line("a\n" + "y" * 300, n=10) == "y" * 10


# ---------------------------------------------------------------- split_list
def test_split_list_empty_and_none():
    assert rr.split_list("") == []
    assert rr.split_list(None) == []
    assert rr.split_list("   ") == []


def test_split_list_normalizes():
    assert rr.split_list("`Tb_A`, TB-b , C") == ["tb_a", "tb-b", "c"]
    assert rr.split_list("a,,b,") == ["a", "b"]
    assert rr.split_list(123) == ["123"]  # 非 str 入参走 str()


# ---------------------------------------------------------------- 日期函数
def test_shift_date_roundtrip():
    assert rr.shift_date("20261123", 1) == "20261124"
    assert rr.shift_date("20261130", 1) == "20261201"   # 跨月
    assert rr.shift_date("20261231", 1) == "20270101"   # 跨年
    assert rr.shift_date("20260301", -1) == "20260228"  # 平年
    assert rr.shift_date("20240301", -1) == "20240229"  # 闰年


def test_shift_date_illegal():
    with pytest.raises(ValueError):
        rr.shift_date("2026-11-23", 1)
    with pytest.raises(ValueError):
        rr.shift_date("", 1)


def test_weekday_of():
    # 2026-11-23 是周一；2026-11-29 是周日
    assert rr.weekday_of("20261123") == 0
    assert rr.weekday_of("20261129") == 6


def test_is_month_end():
    assert rr.is_month_end("20261130") is True
    assert rr.is_month_end("20261129") is False
    assert rr.is_month_end("20260228") is True
    assert rr.is_month_end("20240229") is True   # 闰年
    assert rr.is_month_end("20260227") is False


def test_yesterday_consistent_with_today():
    assert rr.yesterday_str() == rr.shift_date(rr.today_str(), -1)


# ---------------------------------------------------------------- skip_reason
def test_skip_reason_policy_0_never_skips():
    assert rr.skip_reason(0, "20261123") is None
    assert rr.skip_reason(None, "20261123") is None
    assert rr.skip_reason("", "20261123") is None


def test_skip_reason_policy_4():
    assert rr.skip_reason(4, "20261123") == "废弃任务"


def test_skip_reason_policy_1():
    today = rr.today_str()
    assert rr.skip_reason(1, rr.shift_date(today, -1)) is None      # 数据日=昨天
    assert rr.skip_reason(1, rr.shift_date(today, -3)) is not None  # 回溯旧数据


def test_skip_reason_policy_7():
    assert rr.skip_reason(7, "20261129") is None   # 周日
    assert rr.skip_reason(7, "20261128") == "非周日"


def test_skip_reason_policy_31():
    assert rr.skip_reason(31, "20261130") is None   # 月底
    assert rr.skip_reason(31, "20261129") == "非月底"


def test_skip_reason_illegal_run_date():
    with pytest.raises(ValueError):
        rr.skip_reason(7, "not-a-date")


# ---------------------------------------------------------------- default_dsn
def test_default_dsn_env_first(monkeypatch):
    monkeypatch.setenv("LUX_PG_DSN", "host=env-host dbname=d")
    monkeypatch.setitem(sys.modules, "vault", _FakeVault("host=vault-host"))
    assert rr.default_dsn() == "host=env-host dbname=d"


def test_default_dsn_vault_fallback(monkeypatch):
    monkeypatch.setenv("LUX_PG_DSN", "")
    monkeypatch.setitem(sys.modules, "vault", _FakeVault("host=vault-host"))
    assert rr.default_dsn() == "host=vault-host"


def test_default_dsn_all_missing(monkeypatch):
    monkeypatch.setenv("LUX_PG_DSN", "")
    monkeypatch.setitem(sys.modules, "vault", None)     # import 报 ImportError -> 回退
    monkeypatch.setitem(sys.modules, "configs", None)
    assert rr.default_dsn() == ""


class _FakeVault(object):
    def __init__(self, dsn):
        self._dsn = dsn

    def pg_dsn(self):
        return self._dsn


# ---------------------------------------------------------------- fake conn
class _FakeCursor(object):
    def __init__(self, rows=None, fail=False):
        self.calls = []
        self.rows = rows if rows is not None else []
        self._fail = fail
        self.closed = False

    def execute(self, sql, args=None):
        if self._fail:
            raise RuntimeError("boom")
        self.calls.append((sql, args))

    def fetchall(self):
        return self.rows

    def close(self):
        self.closed = True


class _FakeConn(object):
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor


def test_tick_sends_expected_updates():
    cur = _FakeCursor()
    conn = _FakeConn(cur)
    rr.tick(conn, "wf_tasks", "20261123_01")
    assert len(cur.calls) == 6
    assert cur.closed is True
    for sql, args in cur.calls:
        assert "wf_tasks" in sql
        assert "20261123_01" in [str(a) for a in args]
    # 第三条（重试）与第四条（置 BLOCKED）按 FAILED 分流
    assert "state='FAILED' and coalesce(retry_count,0) < coalesce(max_retries,3)" in cur.calls[2][0]
    assert "state='FAILED' and coalesce(retry_count,0) >= coalesce(max_retries,3)" in cur.calls[3][0]


def test_tick_stale_minutes_env(monkeypatch):
    monkeypatch.setenv("TASKS_STALE_MINUTES", "45")
    cur = _FakeCursor()
    rr.tick(_FakeConn(cur), "wf_tasks", "r1")
    sql4, args4 = cur.calls[4]
    assert args4 == ("RUNNING 超过 45 分钟无心跳，自动回收", "r1", 45)


def test_tick_stale_minutes_bad_env(monkeypatch):
    monkeypatch.setenv("TASKS_STALE_MINUTES", "not-a-number")
    cur = _FakeCursor()
    rr.tick(_FakeConn(cur), "wf_tasks", "r1")
    assert cur.calls[4][1][2] == 30  # 坏值回退默认 30


def test_alert_blocked_falls_back_to_tempfile(monkeypatch, tmp_path):
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    rows = [("r1", "tk", 0, 1, 3, "upstream", "依赖任务失败: x", "err", None, None, "w1")]
    cur = _FakeCursor(rows=rows)
    rr.alert_blocked(_FakeConn(cur), "wf_tasks", "r1", "wf", "BLOCKED")
    out = tmp_path.joinpath("wf_r1.json")
    assert out.exists()
    body = json.loads(out.read_text(encoding="utf-8"))
    assert body["workflow"] == "wf"
    assert body["run_id"] == "r1"
    assert body["status"] == "BLOCKED"
    assert body["blocked"] == [list(r) for r in rows]
    assert cur.closed is True


def test_alert_blocked_swallows_cursor_failure(capsys):
    cur = _FakeCursor(fail=True)
    rr.alert_blocked(_FakeConn(cur), "wf_tasks", "r1", "wf", "IDLE")  # 不应抛
    assert "boom" in capsys.readouterr().err


# ---------------------------------------------------------------- Ready
class _FakePsycopg2(object):
    @staticmethod
    def connect(dsn):
        return _FakeConn(_FakeCursor())


def _ready(monkeypatch, **kw):
    monkeypatch.setitem(sys.modules, "psycopg2", _FakePsycopg2)
    return rr.Ready("wf_tpl", "wf_run", "wf_tasks", **kw)


def test_ready_instantiation_is_lazy_and_wired(monkeypatch):
    ready = _ready(monkeypatch, workflow="demo", dsn="host=x")
    assert ready.psycopg2 is _FakePsycopg2
    assert ready.conn.autocommit is True
    assert ready.workflow == "demo"
    assert ready.idle_exit == 900 and ready.poll == 30  # 默认值与真源一致


def test_ready_main_not_migrated():
    assert not hasattr(rr.Ready, "main")  # main/parse_args 不搬


def test_ready_dry_run_detects_conflicts_and_cycles(monkeypatch):
    ready = _ready(monkeypatch)
    rows = [
        # key, node, paths, out, inp, deps_by, manual, enabled, policy
        ("a", 0, "", "t1", "", 1, [], 1, 0),
        ("b", 1, "", "t1", "t1", 1, [], 1, 0),   # 输出表冲突 t1
        ("c", 2, "", "t3", "", 1, ["d"], 1, 0),  # depends_on 指向不存在
        ("d", 3, "", "t4", "", 1, ["c"], 1, 0),  # a<->d 之外的 c<->d 成环
        ("e", 4, "", "t5", "", 1, [], 1, 99),    # 非法 run_policy 枚举
    ]
    ready.q = lambda sql, args=None, fetch=False: (rows if fetch else None)
    assert ready.dry_run() == 1


def test_ready_dry_run_clean_graph(monkeypatch):
    ready = _ready(monkeypatch)
    rows = [
        ("a", 0, "", "t1", "", 1, [], 1, 0),
        ("b", 1, "", "t2", "t1", 1, [], 1, 31),
    ]
    ready.q = lambda sql, args=None, fetch=False: (rows if fetch else None)
    assert ready.dry_run() == 0


def test_ready_finish_status(monkeypatch):
    ready = _ready(monkeypatch)
    # 仍有活跃 -> None
    ready.summary = lambda run_id: [("RUNNING", 2)]
    assert ready.finish_status("r1") is None
    # 有失败 -> BLOCKED
    ready.summary = lambda run_id: [("FAILED", 1), ("COMPLETED", 3)]
    assert ready.finish_status("r1") == "BLOCKED"
    # 全完成 -> DONE
    ready.summary = lambda run_id: [("COMPLETED", 3)]
    assert ready.finish_status("r1") == "DONE"


def test_ready_apply_policy(monkeypatch):
    ready = _ready(monkeypatch)
    executed = []

    def fake_q(sql, args=None, fetch=False):
        if fetch:
            return [("keep", 0), ("drop", 4), ("sunday", 7)]
        executed.append((sql, args))
        return None

    ready.q = fake_q
    skipped = ready.apply_policy("r1", "20261128")  # 周六：sunday 跳过
    assert [k for k, _, _ in skipped] == ["drop", "sunday"]
    assert len(executed) == 2  # 只 update 跳过的两个任务


# ---------------------------------------------------------------- 导入安全
def test_module_import_does_not_require_psycopg2():
    # ready_rules 已在模块顶部 import；能走到这里说明 import 不崩
    assert callable(rr.tick)
    assert callable(rr.skip_reason)
    assert callable(rr.default_dsn)
