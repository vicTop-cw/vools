# -*- coding: utf-8 -*-
"""actus/tests/test_error_codes_r6_mcp.py — 剩余无测试引用错误码·第二批（mcp_server 模块）。

背景：12 时轮 T0.3 首批补了 12 个高频码（executor/resolver/validate），剩余中低频码
按 T0r4.3 要求分批补齐。本文件覆盖 mcp_server 模块的 handler 错误码：
  artifacts_error / cleanup_error / deps_error / export_error / missing_action_id /
  missing_description / missing_language / records_error / runtime_error /
  validation_error / vault_error

纪律：每个用例都走**真实边界路径**（缺参直返 / 依赖函数抛异常 / schema 校验失败 /
MCP 分发兜底），断言返回的 error.code；不是只对源码字符串做断言。
隔离：ACTUS_META_DIR 由 conftest 的 session/function autouse fixture 钉到 tmp。
py3.8+ 口径：只用标准库 + pytest，% 格式化（与同目录文件一致）。
"""
import importlib
import io
import json

import pytest

import _ai_local_bootstrap  # noqa: F401 — 必须先于 vools.actus 导入
_ai_local_bootstrap.install()

mcp = importlib.import_module('vools.actus.mcp_server')


def _payload(result):
    """text_result → dict。"""
    return json.loads(result['content'][0]['text'])


def _code(result):
    return _payload(result)['error']['code']


def _raise(*_args, **_kwargs):
    raise RuntimeError('r6 trigger boom')


class TestMissingParamHandlersR6:
    """handler 自校验：参数存在但为空/缺失 → 真实直返，不进下游。"""

    def test_missing_language(self):
        """_handle_execute 无 language → missing_language。"""
        assert _code(mcp._handle_execute({})) == 'missing_language'

    def test_missing_description(self):
        """_handle_evolve 无 description → missing_description。"""
        assert _code(mcp._handle_evolve({})) == 'missing_description'

    def test_missing_action_id_repair(self):
        """_handle_evolve_repair 无 action_id → missing_action_id。"""
        assert _code(mcp._handle_evolve_repair({})) == 'missing_action_id'

    def test_missing_action_id_history(self):
        """_handle_evolve_history 无 action_id → missing_action_id（另一条触发路径）。"""
        assert _code(mcp._handle_evolve_history({})) == 'missing_action_id'


class TestDependencyHandlersR6:
    """依赖检查 handler：底层函数抛异常 → deps_error。"""

    def test_deps_check_error(self, monkeypatch):
        dep = importlib.import_module('vools.actus.dependency')
        monkeypatch.setattr(dep, 'check_action_deps', _raise)
        result = mcp._handle_deps_check({'action_id': 'a.b'})
        assert _code(result) == 'deps_error'

    def test_dep_tree_error(self, monkeypatch):
        dep = importlib.import_module('vools.actus.dependency')

        class _BrokenResolver(object):
            def get_dep_tree(self, _action_id):
                raise RuntimeError('tree boom')

        monkeypatch.setattr(dep, 'get_resolver', lambda: _BrokenResolver())
        result = mcp._handle_dep_tree({'action_id': 'a.b'})
        assert _code(result) == 'deps_error'


class TestRecordsHandlersR6:
    """records/artifacts handler：底层函数抛异常 → 各自 error 码。"""

    def test_records_list_error(self, monkeypatch):
        rec = importlib.import_module('vools.actus.records')
        monkeypatch.setattr(rec, 'list_run_records', _raise)
        assert _code(mcp._handle_records_list({})) == 'records_error'

    def test_records_export_error(self, monkeypatch):
        rec = importlib.import_module('vools.actus.records')
        monkeypatch.setattr(rec, 'export_records', _raise)
        assert _code(mcp._handle_records_export({})) == 'export_error'

    def test_artifacts_list_error(self, monkeypatch):
        rec = importlib.import_module('vools.actus.records')
        monkeypatch.setattr(rec, 'list_artifacts', _raise)
        assert _code(mcp._handle_artifacts_list({})) == 'artifacts_error'

    def test_artifacts_cleanup_error(self, monkeypatch):
        rec = importlib.import_module('vools.actus.records')
        monkeypatch.setattr(rec, 'cleanup_artifacts', _raise)
        assert _code(mcp._handle_artifacts_cleanup({})) == 'cleanup_error'


class TestExecuteRuntimeR6:
    """execute handler：runtime 层抛 RuntimeError → runtime_error（区别于 execution_error）。"""

    def test_runtime_error(self, monkeypatch):
        runtimes = importlib.import_module('vools.actus.runtimes')
        monkeypatch.setattr(runtimes, 'get_available_runtimes', lambda: ['python'])
        monkeypatch.setattr(runtimes, 'execute_block', _raise)
        # timeout=0 → 不启用线程池墙钟闸门，异常直达 except RuntimeError
        result = mcp._handle_execute(
            {'language': 'python', 'code': 'pass', 'timeout': 0})
        assert _code(result) == 'runtime_error'


class TestTriggerValidationR6:
    """trigger 注册 handler：非法配置 → validate_trigger 返回错误 → validation_error。"""

    def test_validation_error_bad_type(self):
        result = mcp._handle_triggers_add({'action_id': 'a.b', 'type': 'no_such_type'})
        assert _code(result) == 'validation_error'

    def test_validation_error_cron_missing_expr(self):
        result = mcp._handle_triggers_add({'action_id': 'a.b', 'type': 'cron'})
        assert _code(result) == 'validation_error'


class TestVaultDispatchR6:
    """MCP vault 分发：底层抛异常 → _call_tool 内部分支的 vault_error。"""

    def test_vault_error(self, monkeypatch):
        vault = importlib.import_module('vools.actus.vault')
        monkeypatch.setattr(vault, 'resolve_secret', _raise)
        server = mcp.MCPServer(stdout=io.BytesIO())
        raw = server._call_tool({'name': 'actus_vault_get',
                                 'arguments': {'key': 'R6_KEY'}})
        assert raw['isError'] is True
        assert _code(raw) == 'vault_error'
