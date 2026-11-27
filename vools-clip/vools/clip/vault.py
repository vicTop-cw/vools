# -*- coding: utf-8 -*-
"""vault —— Clip 侧配置读取（环境变量 / ~/.vools/config.py）的薄别名层。

Clip 格式层退化（计划 §3.5 / T0.5.2）：配置读取与 PG DSN 保持原语义
（vools.crypto 无配置读取等价物）；enc1 令牌解密继续复用核心
vools.data.vtext.VText.unZipB64 —— vools.crypto 的 Encryptor/Decryptor
只提供 hash/HMAC/注册式算法，无 enc1/unZipB64 等价物，差异登记见
tests/clip_parity/CLIP_FORMAT_DEGRADATION.md。不新增 API。
不落明文凭据：PG DSN 只从 CLIP_PG_DSN / PG_DSN 或用户配置文件读取；
可选解密缺失时明确报错。
"""
from __future__ import absolute_import

import os

__all__ = ["get", "pg_dsn", "decrypt", "config_path"]

_DEFAULTS = {
    "task_table": "vic_p3_tasks",
    "share_dir": "",
    "send_dir": "SEND",
}


def config_path():
    return os.path.join(os.path.expanduser("~"), ".vools", "config.py")


def get(key, default=""):
    """优先级：CLIP_<KEY> 环境变量 > ~/.vools/config.py 的 CLIP_<KEY> > default。"""
    env_key = "CLIP_" + str(key).upper()
    value = os.environ.get(env_key)
    if value is not None:
        return value
    path = config_path()
    if os.path.isfile(path):
        ns = {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                exec(compile(f.read(), path, "exec"), ns)
            value = ns.get(env_key)
            if value is not None:
                return value
        except Exception:
            pass
    return _DEFAULTS.get(key, default)


def pg_dsn():
    """PG 连接串：只从环境变量 / 用户配置读取，代码里无账号字面量。"""
    return get("pg_dsn", "") or os.environ.get("PG_DSN", "")


def decrypt(token):
    """密文解密：复用核心 VText；不可用时不猜、明确报错。"""
    if not token:
        return ""
    try:
        from vools.data.vtext import VText
        return VText(str(token)).unZipB64()
    except ImportError:
        raise RuntimeError("vools.clip.vault.decrypt 需要核心库 vools.data.vtext")
