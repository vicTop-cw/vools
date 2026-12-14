# -*- coding: utf-8 -*-
"""R121 — 探测层 WSL 语义与缓存（2026-12-14 性能修复回归）。

背景：`discover_all(include_wsl=False)` 旧实现仍会在 `probe_with_extra_paths`
内部做 WSL 回退（~30s）；且 WSL 逐语言探测、结果不缓存，重复调用累计分钟级。
本组锁定三条契约：
1. `include_wsl=False` → **完全不打 WSL**；
2. `probe_all_wsl` 结果有 TTL 缓存（第二次调用不再付冷启动）；
3. `VOOLS_WSL_FALLBACK=0` → `resolve_compiler` 不查 WSL。
"""
import copy
import time

import pytest

from vools.bridge import probe, auto_discovery
from vools.bridge import configs


class _FakeCompleted(object):
    def __init__(self, out=b''):
        self.returncode = 0
        self.stdout = out
        self.stderr = b''


def test_include_wsl_false_never_touches_wsl(monkeypatch):
    called = {'n': 0}

    def _boom(*a, **k):
        called['n'] += 1
        raise AssertionError('include_wsl=False 时不得调用 WSL 探测')

    monkeypatch.setattr(probe, 'probe_all_wsl', _boom)
    # probe_with_extra_paths 内部的 WSL 回退同样不得触发
    monkeypatch.setattr(probe, '_IS_WINDOWS', True)
    monkeypatch.setattr(probe, '_probe_one_wsl', _boom)
    probe._REPORT_CACHE.clear()
    rep = probe.probe_with_extra_paths(languages=['go'], include_wsl=False)
    assert rep.host == 'local'
    assert called['n'] == 0


def test_probe_all_wsl_is_cached(monkeypatch):
    probe._ALL_WSL_REPORT_CACHE.clear()
    probe._ALL_WSL_REPORT_CACHE_TTL = 300.0
    calls = {'n': 0}
    real = probe.probe_wsl

    def _spy(*a, **k):
        calls['n'] += 1
        return real(*a, **k)

    monkeypatch.setattr(probe, 'probe_wsl', _spy)
    monkeypatch.setattr(probe, 'list_wsl_distributions', lambda: ['FakeDistro'])
    monkeypatch.setattr(probe, '_run_cmd_timeout',
                        lambda *a, **k: _FakeCompleted(b'Fake Linux'))
    first = probe.probe_all_wsl(languages=['go'])
    second = probe.probe_all_wsl(languages=['go'])
    assert calls['n'] == 1, '第二次必须命中 TTL 缓存'
    assert len(first) == len(second) == 1


def test_wsl_which_map_parses_batch_output(monkeypatch):
    def _fake(*a, **k):
        return _FakeCompleted(b'V|go|go|/usr/local/go/bin/go\nV|node|node|/usr/bin/node\n')

    monkeypatch.setattr(probe, '_run_cmd_timeout', _fake)
    m = probe._wsl_which_map('FakeDistro', ['go', 'node', 'lua'])
    assert m == {'go': '/usr/local/go/bin/go', 'node': '/usr/bin/node'}


def test_wsl_fallback_env_switch(monkeypatch):
    """VOOLS_WSL_FALLBACK=0 → resolve_compiler 不查 WSL（返回 None 即可）。"""
    monkeypatch.setenv('VOOLS_WSL_FALLBACK', '0')
    monkeypatch.setattr(configs, '_IS_WINDOWS', True)
    # 保证 PATH 上也找不到，才能走到 WSL 分支
    monkeypatch.setattr(configs.shutil, 'which', lambda c: None)

    import vools.bridge.core.wsl as wsl_mod
    calls = {'n': 0}

    def _spy(cmd):
        calls['n'] += 1
        return False

    monkeypatch.setattr(wsl_mod, 'check_wsl_command', _spy)
    configs.resolve_compiler('lua')
    assert calls['n'] == 0, '开关关闭时不得触发任何 WSL 查询'
