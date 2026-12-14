# -*- coding: utf-8 -*-
"""R122 — MCP SSE 传输契约测试（2026-12-14 重写回归）。

锁三条：
1. GET /sse 首帧是规范 `event: endpoint` + `data: /message?session_id=...`
   （旧实现写 `message:`，标准客户端解析不到）；
2. POST 在同一条 SSE 长连接存活期间仍可即时处理（旧单线程 HTTPServer 会
   被长连接饿死，实测 POST 6s 超时）；
3. 两个客户端各自会话隔离（旧全局单 writer 会串话）。
"""
import json
import threading
import urllib.error
import urllib.request

import pytest

from vools.actus.mcp_sse import serve_sse, SSEServerHandler
from http.server import ThreadingHTTPServer

import socket


def _free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture()
def sse_server():
    SSEServerHandler.sessions.clear()
    SSEServerHandler.mcp_servers.clear()
    port = _free_port()
    httpd = ThreadingHTTPServer(('127.0.0.1', port), SSEServerHandler)
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    try:
        yield port
    finally:
        httpd.shutdown()
        httpd.server_close()
        SSEServerHandler.sessions.clear()
        SSEServerHandler.mcp_servers.clear()


class _Client(object):
    def __init__(self, port):
        self.port = port
        self.endpoint = None
        self.msgs = []
        self._lock = threading.Lock()
        self._resp = urllib.request.urlopen(
            'http://127.0.0.1:%d/sse' % port, timeout=30)
        threading.Thread(target=self._read, daemon=True).start()
        for _ in range(100):
            if self.endpoint:
                break
            threading.Event().wait(0.05)

    def _read(self):
        ev = None
        for raw in self._resp:
            line = raw.decode('utf-8', 'replace').rstrip(chr(10)).rstrip(chr(13))
            if line.startswith('event:'):
                ev = line.split(':', 1)[1].strip()
            elif line.startswith('data:'):
                payload = line.split(':', 1)[1].strip()
                if ev == 'endpoint' and self.endpoint is None:
                    self.endpoint = payload
                elif payload.startswith('{'):
                    with self._lock:
                        self.msgs.append(json.loads(payload))

    def post(self, msg):
        req = urllib.request.Request(
            'http://127.0.0.1:%d%s' % (self.port, self.endpoint or '/message'),
            data=json.dumps(msg).encode('utf-8'),
            headers={'Content-Type': 'application/json'})
        return urllib.request.urlopen(req, timeout=10).read()

    def wait(self, want_id, timeout=20.0):
        import time
        end = time.time() + timeout
        while time.time() < end:
            with self._lock:
                for m in self.msgs:
                    if m.get('id') == want_id:
                        return m
            time.sleep(0.05)
        return None


def test_endpoint_event_is_spec_compliant(sse_server):
    c = _Client(sse_server)
    assert c.endpoint and c.endpoint.startswith('/message?session_id=')
    assert SSEServerHandler.sessions, 'GET /sse 必须注册一个会话'


def test_post_works_while_sse_stream_is_open(sse_server):
    c = _Client(sse_server)
    ok = c.post({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                 'params': {'protocolVersion': '2024-11-05',
                            'capabilities': {}, 'clientInfo': {'name': 't', 'version': '0'}}})
    assert ok == b'OK'
    m = c.wait(1)
    assert m and m['result']['serverInfo']['name'] == 'actus-mcp'


def test_tools_list_over_sse(sse_server):
    c = _Client(sse_server)
    c.post({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
            'params': {'protocolVersion': '2024-11-05', 'capabilities': {},
                       'clientInfo': {'name': 't', 'version': '0'}}})
    c.wait(1)
    c.post({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}})
    m = c.wait(2)
    tools = m['result']['tools']
    assert tools and all('name' in t for t in tools)


def test_two_sessions_are_isolated(sse_server):
    a = _Client(sse_server)
    b = _Client(sse_server)
    assert a.endpoint != b.endpoint
    for c in (a, b):
        c.post({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                'params': {'protocolVersion': '2024-11-05', 'capabilities': {},
                           'clientInfo': {'name': 't', 'version': '0'}}})
        assert c.wait(1) is not None
    # 只有 a 发 tools/list —— b 不应收到该响应
    a.post({'jsonrpc': '2.0', 'id': 7, 'method': 'tools/list', 'params': {}})
    assert a.wait(7) is not None
    assert b.wait(7, timeout=1.0) is None, '会话之间不得串话'


def test_post_without_session_conflicts(sse_server):
    SSEServerHandler.sessions.clear()
    req = urllib.request.Request(
        'http://127.0.0.1:%d/message' % sse_server,
        data=json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}).encode(),
        headers={'Content-Type': 'application/json'})
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req, timeout=10)
    assert exc.value.code == 409
