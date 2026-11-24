# -*- coding: utf-8 -*-
"""codec —— 任务正文压缩编码（enc1 令牌，底层复用 vools.data.pack）。

令牌格式：enc1:<algo>:<base64(pack_rows_json)>；algo ∈ lzma | zlib | none。
不自己实现压缩 / base64：一律调用 W1 的 vools.data.pack.pack_bytes / unpack_rows。
"""
from __future__ import absolute_import

import base64
import json

from vools.data.pack import pack_bytes, unpack_rows

__all__ = ["TOKEN_PREFIX", "DEFAULT_ALGO", "encode_text", "decode_text",
           "is_encoded", "encode_task_payload", "decode_task_payload"]

TOKEN_PREFIX = "enc1"
DEFAULT_ALGO = "lzma"
_ALGS = ("lzma", "zlib", "none")


def _to_bytes(text):
    return text if isinstance(text, bytes) else str(text).encode("utf-8")


def is_encoded(token):
    return isinstance(token, str) and token.startswith(TOKEN_PREFIX + ":")


def encode_text(text, algo=DEFAULT_ALGO):
    algo = (algo or DEFAULT_ALGO).lower()
    if algo not in _ALGS:
        raise ValueError("codec: 不支持的算法 %r" % algo)
    rows = pack_bytes(_to_bytes(text), "payload", algo=algo)
    blob = base64.b64encode(json.dumps(rows).encode("utf-8")).decode("ascii")
    return "%s:%s:%s" % (TOKEN_PREFIX, algo, blob)


def decode_text(token):
    if not is_encoded(token):
        return token
    head, algo, blob = token.split(":", 2)
    if head != TOKEN_PREFIX or algo not in _ALGS:
        raise ValueError("codec: 令牌不合法: %r" % token[:40])
    rows = json.loads(base64.b64decode(blob.encode("ascii")).decode("utf-8"))
    raw = unpack_rows([(int(xh), str(content)) for xh, content in rows])
    return raw.decode("utf-8")


def encode_task_payload(payload, algo=DEFAULT_ALGO):
    return encode_text(json.dumps(payload, ensure_ascii=False,
                                  default=str), algo)


def decode_task_payload(token):
    if not token:
        return {}
    return json.loads(decode_text(token))
