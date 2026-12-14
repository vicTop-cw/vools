"""MCP SSE transport（docs/10 §A.1）：零依赖 stdlib http.server 实现。

SSE 模式让浏览器 / 远程 AI 客户端通过 HTTP 长连接接入 Actus：
- GET  /sse    → 建立 SSE 流；首帧 `event: endpoint` + `data: /message?session_id=...`
- POST /message?session_id=... → 接收 client→server JSON-RPC，响应推回该会话的 SSE 流

2026-12-14 重写（SSE 验收发现两处致命问题）：
1. 旧实现用单线程 `HTTPServer`——GET /sse 长连接会**阻塞整个 server**，
   任何 POST 都拿不到响应（实测 6s 超时）；
2. 旧实现 endpoint 帧写的是 `message: /message`，不是 MCP SSE 规范的
   `data: ...`，标准客户端解析不到 endpoint；
3. 旧实现全局单 writer + 单 MCPServer——多客户端==串话。
现：`ThreadingHTTPServer`（连接级线程）+ **每连接独立会话**
（writer + MCPServer），POST 按 session_id 路由。

与 stdio 版共用 MCPServer.handle() 逻辑，仅 I/O 适配层不同。
"""

__all__ = ['SSEServerHandler', 'serve_sse']

import json
import threading
import time
import uuid
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

from .mcp_server import MCPServer

_NL = chr(10)


class _SseWriter:
    """非阻塞 SSE 写入器：POST handler 把响应推入队列，SSE handler 转发给客户端。"""

    def __init__(self):
        self._queue = []
        self._event = threading.Event()
        # 队列读改写必须串行化：旧实现 `list(_queue)` + `_queue.clear()` 两步
        # 之间若插入一次 `write()`，那段数据会被 clear 一起抹掉——**静默丢失**
        # MCP 响应（不发异常，客户端只见「请求石沉大海」），2026-10-16 巡检发现。
        self._lock = threading.Lock()

    def write(self, data: bytes):
        with self._lock:
            self._queue.append(data)
        self._event.set()

    def read_batch(self, timeout: float = 30.0):
        """阻塞等待下一批数据，超时返回空列表。"""
        if not self._event.wait(timeout=timeout):
            return []
        with self._lock:
            # 先 clear 事件再取队列：若 clear 后、释放锁前有 write 进来，
            # 它会在释放后再 set 事件，下一轮 read_batch 仍能收到，不丢数据。
            self._event.clear()
            batch = list(self._queue)
            self._queue.clear()
        return batch


class SSEServerHandler(BaseHTTPRequestHandler):
    """HTTP request handler for MCP SSE transport（每连接一个会话）。"""

    # 类级注册表（由 serve_sse 生命周期管理；会话在连接建立/断开时增删）
    sessions = {}          # session_id -> _SseWriter
    mcp_servers = {}       # session_id -> MCPServer
    sessions_lock = threading.Lock()

    def log_message(self, format, *args):
        """静默日志，避免污染 stderr。"""
        pass

    # ── 会话管理 ────────────────────────────────────────────────

    @classmethod
    def _new_session(cls):
        sid = uuid.uuid4().hex
        writer = _SseWriter()
        with cls.sessions_lock:
            cls.sessions[sid] = writer
            cls.mcp_servers[sid] = MCPServer()
        return sid, writer

    @classmethod
    def _drop_session(cls, sid):
        with cls.sessions_lock:
            cls.sessions.pop(sid, None)
            cls.mcp_servers.pop(sid, None)

    def _resolve_session(self, sid):
        with self.sessions_lock:
            if sid and sid in self.sessions:
                return sid
            if len(self.sessions) == 1:
                return next(iter(self.sessions))
        return None

    # ── GET /sse ──────────────────────────────────────────────

    def do_GET(self):
        """GET /sse：建立 SSE 长连接（首帧下发本会话 endpoint）。"""
        if urlparse(self.path).path != '/sse':
            self.send_error(404, 'Not Found')
            return

        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Connection', 'keep-alive')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()

        sid, writer = self._new_session()
        # MCP SSE 规范：event: endpoint / data: <post-uri>（旧实现写 message:，
        # 标准客户端解析不到 endpoint）
        endpoint = 'event: endpoint' + _NL + 'data: /message?session_id=' + sid + _NL + _NL
        try:
            self.wfile.write(endpoint.encode('utf-8'))
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            self._drop_session(sid)
            return

        while True:
            batch = writer.read_batch(timeout=30.0)
            for data in batch:
                try:
                    text = data.decode('utf-8', 'replace')
                    # 多行 JSON 需逐行 `data:` 前缀，否则客户端按行截断解析失败
                    for line in text.split(_NL):
                        if line:
                            self.wfile.write(('data: ' + line + _NL).encode('utf-8'))
                    self.wfile.write(_NL.encode('utf-8'))
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    self._drop_session(sid)
                    return
            # 心跳：定期发送注释保持连接
            try:
                self.wfile.write((': heartbeat' + _NL + _NL).encode('utf-8'))
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                self._drop_session(sid)
                return

    # ── POST /message ─────────────────────────────────────────

    def do_POST(self):
        """POST /message：接收 client 请求，路由到会话，响应推 SSE 队列。"""
        parsed = urlparse(self.path)
        if parsed.path != '/message':
            self.send_error(404, 'Not Found')
            return

        qs = parse_qs(parsed.query or '')
        want = (qs.get('session_id') or [None])[0]
        sid = self._resolve_session(want)
        if sid is None:
            payload = {'jsonrpc': '2.0', 'id': None, 'error': {
                'code': -32000,
                'message': 'no active SSE session (open GET /sse first, '
                           'or pass ?session_id=)'}}
            body = json.dumps(payload).encode('utf-8')
            self.send_response(409)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        content_length = int(self.headers.get('Content-Length', 0))
        raw = self.rfile.read(content_length)

        try:
            msg = json.loads(raw.decode('utf-8'))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            error_payload = {'jsonrpc': '2.0', 'id': None,
                             'error': {'code': -32700,
                                       'message': 'Parse error: %s' % (exc,)}}
            self.sessions[sid].write(json.dumps(error_payload).encode('utf-8'))
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain')
            self.end_headers()
            self.wfile.write(b'OK')
            return

        server = self.mcp_servers.get(sid)
        response = server.handle(msg) if server is not None else None

        if response is not None:
            self.sessions[sid].write(json.dumps(
                response, ensure_ascii=False).encode('utf-8'))

        # POST 返回 200 OK（JSON-RPC 响应通过 SSE 流推送）
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(b'OK')

    def do_OPTIONS(self):
        """CORS preflight。"""
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()


def serve_sse(host: str = '127.0.0.1', port: int = 8765) -> None:
    """启动 MCP SSE server（docs/10 §A.1）。

    `ThreadingHTTPServer`：SSE 长连接占住一个线程，其余请求（POST/新连接）
    并行处理——单线程 HTTPServer 下 POST 会被长连接饿死（2026-12-14 实测）。
    """
    httpd = ThreadingHTTPServer((host, port), SSEServerHandler)
    print('Actus MCP SSE server listening on http://%s:%d/sse' % (host, port),
          flush=True)
    print('  POST messages to http://%s:%d/message?session_id=...' % (host, port),
          flush=True)
    print('  Press Ctrl+C to stop.', flush=True)

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print(_NL + 'Shutting down SSE server...', flush=True)
        httpd.shutdown()


if __name__ == '__main__':
    import sys
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    serve_sse(port=port)