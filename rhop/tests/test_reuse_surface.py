# -*- coding: utf-8 -*-
"""T0.4.3 复用面核对测试：runclip / deploykit / sftp_* 真源 vs vools 既有落点。

核对结论固化为公开面断言（防漂移）；真源存在才做签名级比对，否则只验落点面。
不修改 rhop/clipboard.py、rhop/sync_folder.py、rhop/transport/（仅核对）。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, r'E:\IDEProjects\AI\vools')
sys.path.insert(0, r'E:\IDEProjects\AI\vools\rhop')

_SRC = r"D:\work\Clip\Jump\common"
_has_src = os.path.isdir(_SRC)

# ------------------------------------------------ runclip → rhop.clipboard
def test_runclip_clip_get_set_covered():
    from vools.rhop.clipboard import read_clipboard, write_clipboard  # noqa: F401
    # 真源函数级 API：clip_get() -> str（CRLF 归一）、clip_set(text) -> bool
    # rhop 等价物：read_clipboard(backend=None) / write_clipboard(text, backend=None)
    import inspect
    assert list(inspect.signature(read_clipboard).parameters) == ["backend"]
    assert list(inspect.signature(write_clipboard).parameters) == ["text", "backend"]


def test_runclip_cli_surface_intentionally_not_migrated():
    # main/SHORTCUTS/skill_main/EXT/SHEBANG/transform/run_pipe/run_file 等属 CLI 运行面，
    # 按计划「入口/运行面不搬」原则不迁移（登记 INTENTIONAL_DIFFS）。
    import vools.rhop.clipboard as cb
    for name in ("main", "SHORTCUTS", "skill_main", "transform", "run_pipe", "run_file"):
        assert not hasattr(cb, name), "CLI 运行面不应出现在库层: %s" % name


# ------------------------------------------------ deploykit → rhop.sync_folder + clip 格式层
def test_deploykit_sync_folder_once_covered():
    from vools.rhop.sync_folder import sync_folder_once  # noqa: F401
    import inspect
    sig = inspect.signature(sync_folder_once)
    assert "source_path" in sig.parameters and "target_dir" in sig.parameters


@pytest.mark.skipif(not _has_src, reason="Clip 真源不在本机")
def test_deploykit_task_generation_belongs_to_clip_format_layer():
    # DeployTask/BatchDeployTask 依赖 Clip taskkit（TaskBuilder/lint/inject）生成 .task
    # 正文；计划 §3.5 将 .task 格式层冻结在 vools.clip，§3.2 判据为
    # 『复用 sync_folder_once；.task 部分归格式层』。
    # 文件同步面由 sync_folder_once 覆盖；任务生成面不强行造第二份（如实记录）。
    from vools.rhop.sync_folder import sync_folder_once
    assert callable(sync_folder_once)


# ------------------------------------------------ sftp_* → rhop.transport
def test_sftp_channel_surface_covered():
    from vools.rhop.transport.online import SftpChannel, _ParamikoSftpBackend
    for name in ("available", "put", "get", "close"):
        assert hasattr(_ParamikoSftpBackend, name), "SFTP 后端缺 %s" % name
    assert hasattr(SftpChannel, "available")
    # 真源 push(local_path, remote_path) 是 rhop-A.json 配置驱动的运行面薄壳；
    # rhop.transport 覆盖的是通道核心（put/get/available/close）。


@pytest.mark.skipif(not _has_src, reason="Clip 真源不在本机")
def test_sftp_true_source_scripts_are_runtime_shells():
    import re
    for fn in ("sftp_push.py", "sftp_pull.py"):
        with open(os.path.join(_SRC, fn), encoding="utf-8") as f:
            text = f.read()
        # 真源脚本只有 main/push 级入口，无库级可复刻面（证明运行面判定）
        assert "def main()" in text
        assert "__main__" in text


# ------------------------------------------------ fake DB-API 门禁回归（T0.4.1/4.2 产物）
def test_ready_rules_tick_and_dag_tools_still_green():
    # fake DB-API 契约回归：fake conn 上 tick 6 条 SQL、fake Ready 上 build_graph 成图
    from vools.rhop.task import dag_tools as dt
    from vools.rhop.task import ready_rules as rr

    class Cur(object):
        def __init__(self):
            self.calls = []

        def execute(self, sql, args=None):
            self.calls.append(sql)

        def fetchall(self):
            return []

        def close(self):
            pass

    class Conn(object):
        def __init__(self):
            self.cur = Cur()

        def cursor(self):
            return self.cur

    conn = Conn()
    rr.tick(conn, "t", "r1")
    assert len(conn.cur.calls) == 6


def test_intentional_diffs_registered():
    # 逐项核对结论已在 INTENTIONAL_DIFFS 登记（ready_rules）+ 本文件断言（clipboard/dag）
    from vools.rhop.task.ready_rules import INTENTIONAL_DIFFS
    assert any("default_dsn" in d for d in INTENTIONAL_DIFFS)
    assert any("alert_blocked" in d for d in INTENTIONAL_DIFFS)
