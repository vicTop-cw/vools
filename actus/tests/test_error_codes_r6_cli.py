# -*- coding: utf-8 -*-
"""actus/tests/test_error_codes_r6_cli.py — 剩余无测试引用错误码·第二批（cli 模块）。

覆盖：index_not_found / invalid_command / visibility_write_failed。
每个用例都通过真实分发/命令函数触发该码，断言 JSON 输出里的 error.code。
py3.8+ 口径：只用标准库 + pytest。
"""
import argparse
import json
import types

import pytest

import _ai_local_bootstrap  # noqa: F401
_ai_local_bootstrap.install()

import vools.actus.cli as cli_mod  # noqa: E402


NS = argparse.Namespace


def _json_out(capsys):
    return json.loads(capsys.readouterr().out)


class TestCliErrorCodesR6:
    def test_invalid_command_vault(self, capsys):
        """vault 未知子命令 → invalid_command（rc=2）。"""
        rc = cli_mod._dispatch_vault(NS(vault_command='no_such_cmd'))
        assert rc == 2
        assert _json_out(capsys)['error']['code'] == 'invalid_command'

    def test_invalid_command_records(self, capsys):
        """records 未知子命令 → invalid_command（rc=2）。"""
        rc = cli_mod._dispatch_records(
            NS(records_command='no_such_cmd', action_id=None,
               limit=10, offset=0, format='json', output=None))
        assert rc == 2
        assert _json_out(capsys)['error']['code'] == 'invalid_command'

    def test_invalid_command_artifacts(self, capsys):
        """artifacts 未知子命令 → invalid_command（rc=2）。"""
        rc = cli_mod._dispatch_artifacts(
            NS(artifacts_command='no_such_cmd', action_id=None, exec_id=None,
               type=None, max_age_days=30, max_count=1000, format='json',
               output=None, limit=10))
        assert rc == 2
        assert _json_out(capsys)['error']['code'] == 'invalid_command'

    def test_index_not_found_json_mode(self, capsys, monkeypatch, tmp_path):
        """registry validate + json + 索引文件不存在 → index_not_found。"""
        monkeypatch.setenv('ACTUS_REPO_ROOT', str(tmp_path))
        # tmp_path 下没有 .actus.registry.json → 真实走 index_not_found 分支
        rc = cli_mod._cmd_registry(NS(
            registry_command='validate', index=None, json_output=True,
            repo=None, fix=False))
        assert rc == 1
        payload = _json_out(capsys)
        assert payload['error']['code'] == 'index_not_found'
        assert payload['status'] == 'failed'

    def test_visibility_write_failed_json_mode(self, capsys, monkeypatch, tmp_path):
        """写可见性失败（底层返回 ok=False）+ json → visibility_write_failed。"""
        action_file = tmp_path / 'demo.actus.schema.md'
        action_file.write_text('# demo', encoding='utf-8')
        fake_action = types.SimpleNamespace(
            path=str(action_file), meta={'visibility': 'public'})
        monkeypatch.setattr('vools.actus.get_action', lambda _aid: fake_action)
        monkeypatch.setattr(
            cli_mod, '_write_action_visibility',
            lambda _path, _level, team=None: (False, 'r6 simulated write failure'))

        rc = cli_mod._cmd_visibility(NS(
            visibility_command='set', level='public', team=None,
            action_id='demo.test', json_output=True))
        assert rc == 1
        payload = _json_out(capsys)
        assert payload['error']['code'] == 'visibility_write_failed'
        assert 'r6 simulated' in payload['error']['message']
