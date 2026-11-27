# -*- coding: utf-8 -*-
"""channel —— 注入通道抽象（剪贴板 / 文件 / PG）的**薄别名层**。

Clip 格式层退化（计划 §3.5 / T0.5.2）：剪贴板读写不再自建 PowerShell 子进程，
统一转发 `vools.rhop.clipboard.write_clipboard`（L123）；变化触发语义由
`vools.reactive.monitoring.clipboard` 提供（本模块不扩张、不新增 API）。
剪贴板不可用时 push 自动回退文件通道（一等公民，不静默丢任务）。
"""
from __future__ import absolute_import

import os
import time

from . import task as _task

__all__ = ["push", "ClipboardChannel", "FileChannel", "PGChannel"]


class ClipboardChannel(object):
    def send(self, text, target=None):
        """薄别名：转发 vools.rhop.clipboard.write_clipboard（函数内惰性）。

        写失败/后端缺失时抛 RuntimeError，保持 push 的文件通道回退语义。
        """
        try:
            from vools.rhop.clipboard import write_clipboard
        except ImportError as exc:
            raise RuntimeError("clipboard unavailable: %s" % exc)
        if not write_clipboard(text):
            raise RuntimeError("clipboard unavailable")
        return "clipboard"


class FileChannel(object):
    def send(self, text, target=None):
        """文件通道：落到 day_dir/task_YYYYmmdd_HHMMSS.task。"""
        folder = target or os.getcwd()
        if not os.path.isdir(folder):
            os.makedirs(folder)
        path = os.path.join(folder, "task_%s.task" % time.strftime("%Y%m%d_%H%M%S"))
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path


class PGChannel(object):
    def __init__(self, dsn=""):
        self.dsn = dsn or ""

    def inject(self, path_or_text):
        """PG 注入：无 DSN / 无后端时明确报错，不伪造连接成功。"""
        if not self.dsn:
            raise RuntimeError("PGChannel: 未配置 CLIP_PG_DSN，无法注入（真机待验）")
        raise RuntimeError("PGChannel: 需部署侧 psycopg2/JDBC 后端（真机待验）")


def push(text, target=None, clipboard=None):
    """先剪贴板，异常则回退文件通道；返回 (通道标识, 位置)。"""
    channel = clipboard if clipboard is not None else ClipboardChannel()
    try:
        return ("clipboard", channel.send(text, target))
    except Exception:
        return ("file", FileChannel().send(text, target))
