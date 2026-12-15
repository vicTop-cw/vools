"""mcp_sse.py 契约测试（Round 47）。

契约（2026-12-15 更新到重写后的会话语义）:
- _SseWriter 队列读写正确（lock 保护，不丢数据）
- do_GET: /sse 首帧是规范 `event: endpoint` + `data: /message?session_id=...`
  （旧 `message:` 帧标准客户端解析不到）
- do_GET: 非 /sse 返回 404
- do_POST: 按 `?session_id=` 路由到会话 + 响应回推该会话 SSE 队列
- do_POST: 非 /message 返回 404；坏 JSON 回 parse error 帧；无会话 409
- do_POST: response=None 时不写入队列
- do_OPTIONS: 正确返回 CORS
- log_message: 静默
- serve_sse: 能启动和关闭（ThreadingHTTPServer）
"""

import io
import json
import threading
from unittest.mock import MagicMock, patch

import pytest

from vools.actus.mcp_sse import _SseWriter, SSEServerHandler, serve_sse


class TestSseWriter:
    """_SseWriter 队列读写。"""

    def test_write_and_read(self):
        w = _SseWriter()
        w.write(b'hello')
        batch = w.read_batch(timeout=1)
        assert batch == [b'hello']

    def test_write_multiple(self):
        w = _SseWriter()
        w.write(b'a')
        w.write(b'b')
        batch = w.read_batch(timeout=1)
        assert batch == [b'a', b'b']

    def test_read_timeout(self):
        w = _SseWriter()
        batch = w.read_batch(timeout=0.1)
        assert batch == []

    def test_read_clears_queue(self):
        w = _SseWriter()
        w.write(b'data')
        batch1 = w.read_batch(timeout=1)
        batch2 = w.read_batch(timeout=0.1)
        assert batch1 == [b'data']
        assert batch2 == []

    def test_write_after_read(self):
        """读到后再写，下一轮能读到。"""
        w = _SseWriter()
        w.write(b'first')
        w.read_batch(timeout=1)
        w.write(b'second')
        batch = w.read_batch(timeout=1)
        assert batch == [b'second']

    def test_concurrent_writes_no_loss(self):
        """并发写入不应丢数据。"""
        w = _SseWriter()
        N = 100
        threads = [threading.Thread(target=lambda: w.write(b'x')) for _ in range(N)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        batch = w.read_batch(timeout=1)
        assert len(batch) == N

    def test_concurrent_writes_and_reads(self):
        """并发读写不应丢数据。"""
        w = _SseWriter()
        N = 50
        results = []
        def reader():
            for _ in range(N):
                batch = w.read_batch(timeout=1)
                results.extend(batch)
        def writer():
            for _ in range(N):
                w.write(b'y')
        t1 = threading.Thread(target=reader)
        t2 = threading.Thread(target=writer)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        assert len(results) == N


@pytest.fixture
def http_session():
    """注册一个类级会话（GET /sse 建会话，POST 按 session_id 路由）。"""
    sid = 'r51-sid'
    writer = _SseWriter()
    server = MagicMock()
    with SSEServerHandler.sessions_lock:
        SSEServerHandler.sessions[sid] = writer
        SSEServerHandler.mcp_servers[sid] = server
    try:
        yield sid, writer, server
    finally:
        SSEServerHandler._drop_session(sid)


class TestDoGet:
    """do_GET 处理（重写后：每连接一个会话）。"""

    def _make_handler(self, path='/sse'):
        h = SSEServerHandler.__new__(SSEServerHandler)
        h.path = path
        h.headers = {}
        h.wfile = io.BytesIO()
        h.send_response = MagicMock()
        h.send_header = MagicMock()
        h.end_headers = MagicMock()
        h.send_error = MagicMock()
        h.log_message = MagicMock()
        return h

    def test_get_sse_sends_endpoint(self, monkeypatch):
        """GET /sse 首帧必须是规范 `event: endpoint` + `data: /message?session_id=`。

        退步了会怎样：写成旧 `message: /message`（或漏 session_id）→ 标准 MCP
        客户端永远等不到 endpoint，POST 也无从路由（2026-12 实测旧实现即此形态）。
        """
        h = self._make_handler()
        writer = _SseWriter()

        class _Stop(Exception):
            pass

        def _boom(timeout=30.0):
            raise _Stop()

        writer.read_batch = _boom
        monkeypatch.setattr(SSEServerHandler, '_new_session',
                            classmethod(lambda cls: ('r51-sid', writer)))
        with pytest.raises(_Stop):
            h.do_GET()
        content = h.wfile.getvalue()
        assert b'event: endpoint' in content
        assert b'data: /message?session_id=r51-sid' in content

    def test_get_wrong_path(self):
        """GET 非 /sse 应返回 404。"""
        h = self._make_handler(path='/wrong')
        h.do_GET()
        h.send_error.assert_called_once_with(404, 'Not Found')


class TestDoPost:
    """do_POST 处理（响应回推会话 SSE 队列；无会话 409）。"""

    def _make_handler(self, path, body=b'{}'):
        h = SSEServerHandler.__new__(SSEServerHandler)
        h.path = path
        h.headers = MagicMock()
        h.headers.get = MagicMock(return_value=str(len(body)))
        h.rfile = io.BytesIO(body)
        h.wfile = io.BytesIO()
        h.send_response = MagicMock()
        h.send_header = MagicMock()
        h.end_headers = MagicMock()
        h.send_error = MagicMock()
        h.log_message = MagicMock()
        return h

    def test_post_message(self, http_session):
        """POST /message?session_id=... 应处理 JSON 并写入该会话 SSE 队列。"""
        sid, writer, server = http_session
        h = self._make_handler('/message?session_id=' + sid)
        response = {'jsonrpc': '2.0', 'id': 1, 'result': 'ok'}
        server.handle.return_value = response
        h.do_POST()
        server.handle.assert_called_once()
        batch = writer.read_batch(timeout=1)
        assert len(batch) == 1
        assert json.loads(batch[0]) == response
        assert h.wfile.getvalue() == b'OK'

    def test_post_wrong_path(self):
        """POST 非 /message 应返回 404。"""
        h = self._make_handler('/wrong')
        h.do_POST()
        h.send_error.assert_called_once_with(404, 'Not Found')

    def test_post_bad_json(self, http_session):
        """坏 JSON → parse error 帧回推会话，HTTP 仍 200（错误走 MCP 层）。"""
        sid, writer, _server = http_session
        h = self._make_handler('/message?session_id=' + sid, b'not json')
        h.do_POST()
        batch = writer.read_batch(timeout=1)
        assert len(batch) == 1
        assert json.loads(batch[0])['error']['code'] == -32700

    def test_post_no_response(self, http_session):
        """response=None 时不写入队列（通知类消息）。"""
        sid, writer, server = http_session
        server.handle.return_value = None
        h = self._make_handler('/message?session_id=' + sid)
        h.do_POST()
        assert writer.read_batch(timeout=0.1) == []

    def test_post_sends_ok(self, http_session):
        """POST 返回 200 OK（响应经 SSE 流推送）。"""
        sid, _writer, server = http_session
        server.handle.return_value = {'jsonrpc': '2.0', 'id': 1}
        h = self._make_handler('/message?session_id=' + sid)
        h.do_POST()
        h.send_response.assert_called_with(200)

    def test_post_without_session_is_409(self, monkeypatch):
        """无任何会话 → 409 + 指引（不许静默丢弃请求）。"""
        monkeypatch.setattr(SSEServerHandler, 'sessions', {})
        monkeypatch.setattr(SSEServerHandler, 'mcp_servers', {})
        h = self._make_handler('/message')
        h.do_POST()
        h.send_response.assert_called_with(409)


class TestDoOptions:
    """do_OPTIONS 处理。"""

    def test_options(self):
        """OPTIONS 应返回 CORS 头。"""
        h = SSEServerHandler.__new__(SSEServerHandler)
        h.send_response = MagicMock()
        h.send_header = MagicMock()
        h.end_headers = MagicMock()
        h.do_OPTIONS()
        h.send_response.assert_called_with(200)
        h.send_header.assert_any_call('Access-Control-Allow-Origin', '*')
        h.send_header.assert_any_call('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        h.send_header.assert_any_call('Access-Control-Allow-Headers', 'Content-Type')


class TestLogMessage:
    """log_message 静默。"""

    def test_log_message(self):
        """log_message 不应输出任何内容。"""
        h = SSEServerHandler.__new__(SSEServerHandler)
        h.log_message('format', 'arg')
        # 没有抛错即通过


class TestServeSse:
    """serve_sse 启动和关闭。"""

    def test_serve_sse_starts_and_stops(self, monkeypatch):
        """serve_sse 能启动并正常关闭。"""
        import http.server
        httpd = MagicMock()
        httpd.serve_forever = MagicMock()

        with patch('vools.actus.mcp_sse.ThreadingHTTPServer', return_value=httpd), \
             patch('vools.actus.mcp_sse.MCPServer', return_value=MagicMock()), \
             patch('builtins.print'):
            # 直接调用 serve_sse 但用 KeyboardInterrupt 退出
            def mock_serve_forever():
                raise KeyboardInterrupt()
            httpd.serve_forever = mock_serve_forever
            serve_sse('127.0.0.1', 0)
            httpd.shutdown.assert_called_once()


class TestModuleExports:
    """模块导出。"""

    def test_all_exports(self):
        """__all__ 应包含 SSEServerHandler 和 serve_sse。"""
        assert 'SSEServerHandler' in __import__('vools.actus.mcp_sse', fromlist=['__all__']).__all__
        assert 'serve_sse' in __import__('vools.actus.mcp_sse', fromlist=['__all__']).__all__
        assert 'MCPServerSSE' not in __import__('vools.actus.mcp_sse', fromlist=['__all__']).__all__
