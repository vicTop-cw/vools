# -*- coding: utf-8 -*-
"""task —— .task 文件构建 / 校验 / 解析 / 注入 / 推送（真源 taskkit 迁入）。

去硬编码：任务表名取 vault.get('task_table')，落盘目录取 vault.get('share_dir')，
编码一律走 codec（底层 vools.data.pack），本模块不重复实现压缩 / base64。
"""
from __future__ import absolute_import

import datetime
import os
import re

from . import channel, codec, vault

__all__ = ["TaskBuilder", "lint", "parse_text", "parse", "inject", "push",
           "evidence_body", "DEFAULT_COLS"]

DEFAULT_COLS = ["step", "table", "ds", "metric", "value", "detail"]


def _task_table():
    return vault.get("task_table", "vic_p3_tasks")


class TaskBuilder(object):
    """拼装 .task：头部字段 + SQL_CONTENT 或 ENC/PAYLOAD 编码形态。"""

    def __init__(self, name, desc, table=None, ds=None, kwargs=None,
                 priority=None, deps=None):
        self.name = str(name).strip()
        self.desc = str(desc).strip()
        self.table = table or _task_table()
        self.ds = ds or datetime.datetime.now().strftime("%Y%m%d")
        self.kwargs = kwargs or {}
        self.priority = priority
        self.deps = deps
        self._body = ""
        self._sql = None
        self._algo = None

    def body(self, code):
        self._body = str(code).strip("\n")
        self._sql = None
        return self

    def sql(self, sql):
        self._sql = str(sql).strip("\n")
        self._body = ""
        return self

    def encoded(self, algo="lzma"):
        self._algo = algo
        return self

    def _inner(self):
        if self._sql is not None:
            return self._sql
        if not self._body:
            raise ValueError("TaskBuilder: body 与 sql 至少写一个")
        return self._body if self._body.lstrip().startswith("#PY#") \
            else "#PY#\n" + self._body

    def render(self):
        if not self.name:
            raise ValueError("TaskBuilder: name 为空")
        lines = ["#task",
                 'TASK_VALUE   = "%s"' % self.name.replace('"', "'"),
                 'TASK_TABLE   = "%s"' % self.table,
                 'EXTRA_DESC   = "%s"' % self.desc.replace('"', "'")]
        if self.priority is not None:
            lines.append("PRIORITY     = %d" % int(self.priority))
        if self.deps:
            lines.append("TASK_DEPS    = %r" % (list(self.deps),))
        text = self._inner()
        if self._algo:
            token = codec.encode_task_payload({
                "sql_content": text, "kwargs": self.kwargs,
                "extra_desc": self.desc})
            lines.append('ENC          = "%s"' % token)
            lines.append('PAYLOAD      = """')
            lines.append("")            # 兼容三引号成对检查；blob 已在 ENC token 内
            lines.append('"""')
        else:
            lines.append('SQL_CONTENT  = """')
            lines.append(text)
            lines.append('"""')
            lines.append("KWARGS       = %r" % (self.kwargs,))
        return "\n".join(lines) + "\n"


def parse_text(content, path="<text>"):
    ns = {}
    exec(compile(content, path, "exec"), ns)
    token = ns.get("ENC") or ""
    boxed = codec.decode_task_payload(token) if token else {}
    sql = boxed.get("sql_content", ns.get("SQL_CONTENT", ""))
    return {
        "name": ns.get("TASK_VALUE") or "",
        "table": ns.get("TASK_TABLE", ""),
        "desc": ns.get("EXTRA_DESC", ""),
        "encoded": bool(token),
        "py": str(sql).lstrip().startswith("#PY#"),
        "sql_content": sql,
        "kwargs": boxed.get("kwargs", ns.get("KWARGS", {})),
    }


def parse(path):
    with open(path, "r", encoding="utf-8") as f:
        return parse_text(f.read(), path)


def lint(text_or_path):
    """静态检查，返回问题列表（空 = 通过）。三种坏例各报一条。"""
    if os.path.isfile(text_or_path):
        with open(text_or_path, "r", encoding="utf-8") as f:
            text = f.read()
        path = text_or_path
    else:
        text, path = text_or_path, None
    errs = []
    lines = text.splitlines()
    if not lines or lines[0].strip() != "#task":
        errs.append("首行必须是 #task")
    m = re.search(r'TASK_TABLE\s*=\s*([^\s#]+)', text)
    if m and not m.group(1).startswith(('"', "'")):
        errs.append("TASK_TABLE 必须加引号")

    names = re.findall(r'^TASK_VALUE\s*=\s*["\']([^"\']+)["\']', text, re.M)
    if len(names) > 1:
        errs.append("TASK_VALUE 重名声明（%d 次）" % len(names))

    token = re.search(r'^ENC\s*=\s*["\']([^"\']+)["\']', text, re.M)
    if token:
        try:
            parsed = codec.decode_task_payload(token.group(1))
        except Exception as e:
            errs.append("PAYLOAD 解码失败: %s" % e)
            parsed = {}
        body = str(parsed.get("sql_content") or "")
    else:
        if "SQL_CONTENT" not in text:
            errs.append("缺少 SQL_CONTENT")
        body = text
    if "\\" in body:
        errs.append("正文含反斜杠（引号地狱风险；请用 codec 编码）")
    if path and not path.lower().endswith(".task"):
        errs.append("文件名应以 .task 结尾")
    return errs


def inject(path_or_text):
    """注入 PG 任务表（走 channel.PGChannel，凭据从 vault 读取）。"""
    return channel.PGChannel(vault.pg_dsn()).inject(path_or_text)


def push(path, day_dir=None):
    """推送任务：剪贴板不可用自动回退文件通道（A9.4）。"""
    target = day_dir or vault.get("share_dir", "")
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    return channel.push(text, target)


def evidence_body(name, ds, cols, steps, ods_tables=None, note=""):
    """取数→CSV→邮件样板（任务正文生成器，纯字符串拼装）。"""
    lines = ["#PY#", "from vools.pyk import vkit",
             "res = {}", "rows = []"]
    for step, sql in steps:
        lines.append("vkit.run_sql_steps(res, rows, [('%s', %r, None)], %r)"
                     % (step, sql, cols))
    lines.append("result = vkit.finish(res, rows, %r, task=%r, ds=%r, note=%r)"
                 % (cols, name, ds, note))
    return "\n".join(lines)
