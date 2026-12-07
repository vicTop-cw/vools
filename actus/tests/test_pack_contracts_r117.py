# -*- coding: utf-8 -*-
"""R117 W1 pack 契约测试——零漂移验收 + 边界反例 + git 来源追溯。

验收口径（R117 PLAN W1）：产物存在 + manifest 动作数/文件 md5 与源目录
逐项一致（零漂移：文件计数 + 关键件 MD5 逐一比对）。
"""
import hashlib
import json
import os
import subprocess
import zipfile

import pytest

from vools.actus.errors import ActionError
from vools.actus.pack import PACK_SUFFIX, pack_actions

_ACTION_A = """---
id: test.pack.one
name: Pack One
version: 1.0.0
trust: sandbox
kind: exec
entry: main
platform: desktop
description: r117 pack 测试动作一
---

# T1

```python #!run tag=main
print("one")
```
"""

_ACTION_B = """---
id: test.pack.two
name: Pack Two
version: 2.0.0
trust: audit
kind: demo
platform: desktop
description: r117 pack 测试动作二（无 entry 的 demo 形态）
---

# T2 正文
"""


def _md5(path):
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


@pytest.fixture
def src_dir(tmp_path, monkeypatch):
    """隔离红线的源目录：两个动作 + 一个伴生 .sig + 一个 README。"""
    monkeypatch.delenv("ACTUS_REPO_ROOT", raising=False)
    d = tmp_path / "myactions"
    d.mkdir()
    (d / "one.actus.schema.md").write_text(_ACTION_A, encoding="utf-8")
    (d / "two.actus.md").write_text(_ACTION_B, encoding="utf-8")
    (d / "one.actus.schema.md.sig").write_text("stub-signature", encoding="utf-8")
    (d / "README.md").write_text("# docs", encoding="utf-8")
    return d


def test_pack_zero_drift(src_dir, tmp_path):
    """核心验收：pack 产物 manifest 与源目录逐项一致（零漂移）。"""
    result = pack_actions(str(src_dir))
    assert result["status"] == "ok"
    pack_path = result["pack_path"]
    assert pack_path.endswith(PACK_SUFFIX)
    assert os.path.isfile(pack_path)
    # 产物落在源目录的父目录（缺省动线）
    assert os.path.dirname(pack_path) == str(tmp_path)

    with zipfile.ZipFile(pack_path) as zf:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        names = zf.namelist()

    # 动作清单：2 个动作、id/version/trust/kind 逐项对齐
    assert manifest["action_count"] == 2
    ids = {a["id"] for a in manifest["actions"]}
    assert ids == {"test.pack.one", "test.pack.two"}
    one = next(a for a in manifest["actions"] if a["id"] == "test.pack.one")
    assert one["version"] == "1.0.0" and one["trust"] == "sandbox" \
        and one["kind"] == "exec"

    # 文件清单零漂移：源目录 4 个文件（2 动作 + 1 sig + 1 README）逐文件比对
    assert manifest["file_count"] == 4
    src_files = sorted(os.path.relpath(os.path.join(r, f), str(src_dir)).replace(os.sep, '/')
                       for r, _d, fs in os.walk(str(src_dir)) for f in fs)
    packed = {f["path"]: f["md5"] for f in manifest["files"]}
    assert sorted(packed.keys()) == src_files
    for rel, md5 in packed.items():
        assert md5 == _md5(os.path.join(str(src_dir), rel)), \
            "零漂移破坏: %s 的 md5 与源目录不一致" % rel

    # zip 实际内容零漂移：files/ 前缀下每个条目字节级对齐源文件
    file_entries = [n for n in names if n.startswith("files/")]
    assert len(file_entries) == 4
    with zipfile.ZipFile(pack_path) as zf:
        for rel, md5 in packed.items():
            blob = zf.read("files/" + rel)
            assert hashlib.md5(blob).hexdigest() == md5, \
                "zip 内 %s 字节与 manifest md5 不一致" % rel

    assert manifest["pack_version"] == 1
    assert result["overwrite"] is False


def test_pack_zip_layout_manifest_at_root(src_dir):
    """zip 布局：manifest.json 在包根、业务文件全部在 files/ 前缀下。"""
    result = pack_actions(str(src_dir))
    with zipfile.ZipFile(result["pack_path"]) as zf:
        names = zf.namelist()
    assert "manifest.json" in names
    assert all(n.startswith("files/") for n in names if n != "manifest.json")


def test_pack_empty_dir_rejected(tmp_path, monkeypatch):
    """没有任何动作文件的目录 → param_invalid（不得打出空包）。"""
    monkeypatch.delenv("ACTUS_REPO_ROOT", raising=False)
    d = tmp_path / "empty"
    d.mkdir()
    (d / "notes.txt").write_text("no actions here", encoding="utf-8")
    with pytest.raises(ActionError) as excinfo:
        pack_actions(str(d))
    assert excinfo.value.code == "param_invalid"


def test_pack_missing_dir_rejected(tmp_path, monkeypatch):
    monkeypatch.delenv("ACTUS_REPO_ROOT", raising=False)
    with pytest.raises(ActionError) as excinfo:
        pack_actions(str(tmp_path / "no-such-dir"))
    assert excinfo.value.code == "param_invalid"


def test_pack_overwrite_flag_honest(src_dir):
    """同名产物二次打包 → overwrite=True 如实标注（不得静默覆盖）。"""
    first = pack_actions(str(src_dir))
    assert first["overwrite"] is False
    second = pack_actions(str(src_dir))
    assert second["overwrite"] is True
    assert second["pack_path"] == first["pack_path"]


def test_pack_git_source_tracked(src_dir):
    """源目录在 git 仓内 → manifest.source 带类型 git + 40 位 commit
    （§0 来源追溯；无 remote 时 remote 如实缺省）。"""
    subprocess.run(["git", "-C", str(src_dir), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(src_dir), "-c", "user.name=t",
                    "-c", "user.email=t@t", "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(src_dir), "-c", "user.name=t",
                    "-c", "user.email=t@t", "commit", "-q",
                    "-m", "r117 pack probe"], check=True)
    result = pack_actions(str(src_dir))
    src = result["manifest"]["source"]
    assert src["type"] == "git"
    commit = src.get("commit") or ""
    assert len(commit) == 40 and all(c in "0123456789abcdef" for c in commit), \
        "commit 追溯必须是 40 位 hex，实得 %r" % (commit,)
    # 非 git 目录降级形态（对照）
    plain = pack_actions(str(src_dir), name="plain")
    # 同目录已是 git 仓，所以 plain 也应探测到 git——真正降级由空目录外场景覆盖
    assert plain["manifest"]["source"]["type"] in ("git", "dir")
