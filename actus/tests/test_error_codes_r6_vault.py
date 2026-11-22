# -*- coding: utf-8 -*-
"""actus/tests/test_error_codes_r6_vault.py — 剩余无测试引用错误码·第二批（vault resolver 模块）。

覆盖：secret_not_found / v1_read_failed。
走真实 resolve_secret 分支：v2 无凭据 → unavailable；v1 缺失 → secret_not_found；
v1 打开失败 → v1_read_failed。不 mock 契约路径本身。
py3.8+ 口径：只用标准库 + pytest。
"""
import importlib

import pytest

import _ai_local_bootstrap  # noqa: F401
_ai_local_bootstrap.install()

vault = importlib.import_module('vools.actus.vault')


@pytest.fixture(autouse=True)
def _no_v2_credentials(monkeypatch):
    """确保 v2 不可用（无凭据 → unavailable，允许回退 v1），隔离跨用例状态。"""
    for name in ('VAULT_IDENTITY_ID', 'VAULT_MACHINE_ID', 'VAULT_PIN'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(vault, '_V2_SESSION_CACHE', {})
    monkeypatch.setattr(vault, '_V2_READONLY_CACHE', {})
    monkeypatch.setattr(vault, '_V2_ERROR_CACHE', {})


class TestVaultResolverErrorCodesR6:
    def test_secret_not_found(self, tmp_path):
        """v1/v2 都没有该密钥 → not_found + secret_not_found。"""
        result = vault.resolve_secret('r6-no-such-secret', 'global',
                                      meta_dir=str(tmp_path / 'meta'))
        assert result['status'] == 'not_found'
        assert result['code'] == 'secret_not_found'
        assert 'r6-no-such-secret' in result['name']

    def test_v1_read_failed_when_v1_unopenable(self, tmp_path):
        """v1 底层打开失败（meta_dir 是文件，Vault 构造抛错）→ error + v1_read_failed。

        _v1_read_secret 把 `Vault(meta_dir)` 的异常收敛为 ('error', ...)；
        resolve_secret 见 v2=unavailable、v1=error → v1_read_failed（不回退）。
        """
        blocker = tmp_path / 'not-a-dir'
        blocker.write_text('occupy this path so <meta_dir>/vault cannot be created',
                           encoding='utf-8')
        result = vault.resolve_secret('r6-v1-broken', 'global',
                                      meta_dir=str(blocker))
        assert result['status'] == 'error'
        assert result['code'] == 'v1_read_failed'
        assert result['source'] == 'v1'
