# -*- coding: utf-8 -*-
"""W4 回归 — TriggerEngine 的 webhook 端口/地址可配（PLAN_ecosystem_fix_20261215）。

修前：`_init_webhooks` 硬编码 `WebhookServer()` → 端口恒 8765，与
`actus desktop` / `actus mcp --transport sse`（都默认 8765）撞车，且无法测。

修后：
- `TriggerEngine(..., webhook_port=0)` → 内核派端口，`status()['webhooks']['port']`
  报**实际**端口（修前 status 只回报配置值 0，拿不到真端口 —— 计划原假设
  \"status 已是实际端口\" 实测不成立，本轮一并订正）；
- 不传 `webhook_port` → 行为不变（8765）。

注：`WebhookServer` 默认 host 2026-12-16 起收紧为 `127.0.0.1`（owner 拍板安全优先），
与 `WebhookConfig` 默认一致；需要外部网卡可达时显式传 `host='0.0.0.0'`。本用例显式传
`webhook_host`，不受默认值变化影响。
"""
import json
import os
import socket
import sys
import time
import urllib.request

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _ai_local_bootstrap  # noqa: E402
_ai_local_bootstrap.install()

from vools.actus.triggers import Trigger, TriggerEngine  # noqa: E402


def _free_port():
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def _engine(port=None):
    fired = []

    # webhook 路径的 executor 是单参（`_safe_call` 只传 trigger；
    # Actus 侧 `TriggerEngine(_executor, md)` 同为单参）。
    def executor(trigger):
        fired.append(trigger.action_id)

    kwargs = {}
    if port is not None:
        kwargs["webhook_port"] = port
    kwargs["webhook_host"] = "127.0.0.1"
    eng = TriggerEngine(executor, **kwargs)
    eng.add_trigger(Trigger("w.port", {"type": "webhook", "key": "evt"}),
                    _persist=False)
    return eng, fired


def test_default_port_stays_8765():
    """不传 webhook_port → 端口仍是 8765（向后兼容）。"""
    eng, _fired = _engine()
    try:
        st = eng.status()
        assert st["webhooks"]["port"] == 8765
    finally:
        eng._webhooks and eng._webhooks.stop()


def test_explicit_port_zero_reports_actual_and_dispatches():
    """port=0 不许被 `or 8765` 吃掉；status 报实际端口，且该端口 POST 能触发。"""
    eng, fired = _engine(port=0)
    eng.start()
    try:
        st = eng.status()
        port = st["webhooks"]["port"]
        assert port and port != 8765, "port=0 必须透传并由内核派端口，status 需报实际值"
        assert st["webhooks"]["running"] is True

        body = json.dumps({"event": "evt", "hello": 1}).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:%d/evt" % port, data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            assert resp.status == 200

        deadline = time.time() + 5.0
        while time.time() < deadline and not fired:
            time.sleep(0.05)
        assert fired, "webhook 应触发 executor 回调"
        assert fired[0] == "w.port"
    finally:
        eng.stop()


def test_explicit_free_port():
    """显式指定空闲端口同样可用（防只支持 0 的特例实现）。"""
    port = _free_port()
    eng, fired = _engine(port=port)
    eng.start()
    try:
        assert eng.status()["webhooks"]["port"] == port
        body = json.dumps({"event": "evt"}).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:%d/" % port, data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            assert resp.status == 200
        deadline = time.time() + 5.0
        while time.time() < deadline and not fired:
            time.sleep(0.05)
        assert fired
    finally:
        eng.stop()