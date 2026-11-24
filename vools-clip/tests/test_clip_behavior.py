# -*- coding: utf-8 -*-
"""vools-clip 行为验收（T0.9.2 / A9.2–A9.4）。"""
import ast
import os
import tempfile

import pytest

from vools.clip import channel, codec, deploy, task


# ==================== A9.2 lint 三坏两好 ====================

def test_a9_2_lint_three_bad_cases():
    bad_unquoted = ('#task\nTASK_VALUE = "x"\nTASK_TABLE = vic_p3_tasks\n'
                    'SQL_CONTENT = """\nselect 1\n"""\n')
    bad_backslash = ('#task\nTASK_VALUE = "x"\nTASK_TABLE = "vic_p3_tasks"\n'
                     'SQL_CONTENT = """\nselect * from t where p = "a\\\\b"\n"""\n')
    bad_duplicate = ('#task\nTASK_VALUE = "x"\nTASK_VALUE = "x"\n'
                     'TASK_TABLE = "vic_p3_tasks"\nSQL_CONTENT = """\nselect 1\n"""\n')
    for text, keyword in ((bad_unquoted, "引号"),
                          (bad_backslash, "反斜杠"),
                          (bad_duplicate, "重名")):
        errs = task.lint(text)
        assert any(keyword in e for e in errs), (keyword, errs)


def test_a9_2_lint_two_good_cases():
    good = task.TaskBuilder("good_one", "ok", ds="20261101").sql(
        "select 1 as n").render()
    assert task.lint(good) == []
    encoded = task.TaskBuilder("good_two", "ok").body(
        "result = 1").encoded("lzma").render()
    assert task.lint(encoded) == []
    parsed = task.parse_text(encoded)
    assert parsed["name"] == "good_two" and parsed["encoded"] is True
    assert "result = 1" in parsed["sql_content"]


def test_codec_roundtrip_via_pack():
    text = 'select * from t where x = "中文" and y = 1'
    token = codec.encode_text(text, "lzma")
    assert codec.is_encoded(token) and token.startswith("enc1:lzma:")
    assert codec.decode_text(token) == text
    assert codec.decode_text(text) == text
    payload = {"sql": text, "n": 2}
    assert codec.decode_task_payload(
        codec.encode_task_payload(payload)) == payload


# ==================== A9.3 deploy.put 写 + 备份 + sha256 ====================

def test_a9_3_put_write_backup_sha256():
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "in")
        dst = os.path.join(tmp, "out")
        with open(src, "wb") as f:
            f.write(b"old content")
        first = deploy.put(src, dst)
        assert os.path.isfile(first["target"]) and not first["backup"]
        assert deploy.sha256(first["target"]) == first["sha256"]
        with open(src, "wb") as f:
            f.write(b"new content")
        second = deploy.put(src, dst)
        assert second["backup"] and os.path.isfile(second["backup"])
        with open(second["backup"], "rb") as f:
            assert f.read() == b"old content"
        with open(second["target"], "rb") as f:
            assert f.read() == b"new content"
        assert deploy.sha256(second["target"]) == second["sha256"]
        assert "in" in deploy.list_files(dst) and "backup" in deploy.list_files(dst)


# ==================== A9.4 剪贴板异常回退文件通道 ====================

def test_a9_4_clipboard_failure_falls_back_to_file(tmpdir):
    class BrokenClipboard(object):
        def send(self, text, target=None):
            raise RuntimeError("clipboard unavailable")

    text = '#task\nTASK_VALUE = "x"\nSQL_CONTENT = """select 1"""\n'
    where = str(tmpdir)
    kind, location = channel.push(text, where, clipboard=BrokenClipboard())
    assert kind == "file" and os.path.isfile(location)
    with open(location, "r", encoding="utf-8") as f:
        assert f.read() == text


def test_a9_4_clipboard_success_path():
    class OKClipboard(object):
        def __init__(self):
            self.sent = None

        def send(self, text, target=None):
            self.sent = text
            return "clipboard"

    cb = OKClipboard()
    kind, location = channel.push("payload", None, clipboard=cb)
    assert kind == "clipboard" and location == "clipboard"
    assert cb.sent == "payload"


# ==================== py3.6 兼容守卫 ====================

def _assert_py36_safe_source(src, label):
    tree = ast.parse(src, label)
    named_expr = getattr(ast, "NamedExpr", None)
    for node in ast.walk(tree):
        assert not isinstance(node, ast.JoinedStr), label + ": f-string"
        if named_expr is not None:
            assert not isinstance(node, named_expr), label + ": walrus"


def test_py36_safe_behavior_test():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "test_clip_behavior.py"),
              "r", encoding="utf-8") as f:
        _assert_py36_safe_source(f.read(), "test_clip_behavior.py")
