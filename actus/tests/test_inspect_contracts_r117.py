# -*- coding: utf-8 -*-
"""R117 W2 inspect 契约测试——体检报告 + secrets 零值泄漏锚 + 完整性对账。

验收口径（R117 PLAN W2）：trust/permissions 与 cfg 一致；敏感动作的
secrets 声明如实呈现（env 注入形态）且**零凭据值泄漏**。
"""
import hashlib
import json
import zipfile

import pytest

from vools.actus.errors import ActionError
from vools.actus.pack import pack_actions
from vools.actus.inspect import inspect_dir, inspect_pack, render_report

# 假凭据值（仅测试弹药；断言报告序列化后不含此串——值泄漏实现必红）
_FAKE_SECRET = "sk-fake-value-r117-DO-NOT-LEAK"

_ACTION_WITH_SECRET = """---
id: test.inspect.secure
name: Secure Action
version: 1.0.0
trust: audit
kind: exec
entry: main
platform: desktop
permissions: [files:read, net:post]
languages: [python]
secrets:
- env: MY_API_TOKEN
  provider: vault
  note: "%(fake)s"
description: 带凭据声明的动作（inspect 泄漏锚）
---

# S

```python #!run tag=main
print("ok")
```
""" % {"fake": _FAKE_SECRET}

_ACTION_PLAIN = """---
id: test.inspect.plain
name: Plain Action
version: 2.0.0
trust: sandbox
kind: exec
entry: main
platform: [desktop, macos]
languages: [python]
description: 普通动作
---

# P

```python #!run tag=main
print("plain")
```
"""


@pytest.fixture
def mixed_dir(tmp_path, monkeypatch):
    monkeypatch.delenv("ACTUS_REPO_ROOT", raising=False)
    d = tmp_path / "mixed"
    d.mkdir()
    (d / "secure.actus.schema.md").write_text(_ACTION_WITH_SECRET, encoding="utf-8")
    (d / "plain.actus.schema.md").write_text(_ACTION_PLAIN, encoding="utf-8")
    return d


def test_inspect_pack_summary_matches(mixed_dir):
    """pack → inspect 全链：动作数/trust 分布/文件数与源一致。"""
    pack_result = pack_actions(str(mixed_dir))
    report = inspect_pack(pack_result["pack_path"])

    assert report["status"] == "ok"
    assert report["summary"]["action_count"] == 2
    assert report["summary"]["file_count"] == 2
    assert report["summary"]["trust_distribution"] == {"audit": 1, "sandbox": 1}
    assert report["integrity"]["mismatches"] == 0

    by_id = {a["id"]: a for a in report["actions"]}
    secure = by_id["test.inspect.secure"]
    # trust/permissions/platform 与 cfg 逐项一致
    assert secure["trust"] == "audit"
    assert secure["permissions"] == ["files:read", "net:post"]
    assert secure["platform"] == ["desktop"]
    assert secure["languages"] == ["python"]
    plain = by_id["test.inspect.plain"]
    assert plain["trust"] == "sandbox"
    assert plain["platform"] == ["desktop", "macos"]


def test_inspect_secrets_env_shape_only_never_values(mixed_dir):
    """核心安全锚：secrets 只呈现 {'env': 名字} 形态，**凭据值零泄漏**。

    鉴别力：cfg 的 secrets 声明里埋了假凭据值（note 字段携带 _FAKE_SECRET），
    任何把声明原样透传/读取值的实现都会让下面的序列化断言变红。
    """
    pack_result = pack_actions(str(mixed_dir))
    report = inspect_pack(pack_result["pack_path"])

    secure = next(a for a in report["actions"] if a["id"] == "test.inspect.secure")
    assert secure["secrets"] == [{"env": "MY_API_TOKEN"}], \
        "secrets 必须收敛为 env 名形态，实得 %r" % (secure["secrets"],)

    blob = json.dumps(report, ensure_ascii=False)
    assert _FAKE_SECRET not in blob, \
        "凭据值泄漏进体检报告（§0 红线）：报告序列化含 %r" % _FAKE_SECRET[:16]
    assert "provider" not in blob, "非名字字段（provider）不得透传"
    assert "note" not in blob, "非名字字段（note）不得透传"


def test_inspect_dir_same_shape_as_pack(mixed_dir):
    """目录体检与包体检同构（分发前自检动线）。"""
    dir_report = inspect_dir(str(mixed_dir))
    pack_report = inspect_pack(pack_actions(str(mixed_dir))["pack_path"])

    assert dir_report["summary"]["action_count"] == pack_report["summary"]["action_count"]
    assert dir_report["summary"]["trust_distribution"] == pack_report["summary"]["trust_distribution"]
    dir_ids = {a["id"] for a in dir_report["actions"]}
    pack_ids = {a["id"] for a in pack_report["actions"]}
    assert dir_ids == pack_ids


def test_inspect_pack_integrity_mismatch_rejected(mixed_dir):
    """§0 不靠信我：包内文件被篡改（md5 与 manifest 不符）→ 拒绝体检。"""
    pack_path = pack_actions(str(mixed_dir))["pack_path"]

    # 篡改包内一个动作文件的字节（保持 zip 结构合法）
    with zipfile.ZipFile(pack_path) as zf:
        items = {n: zf.read(n) for n in zf.namelist()}
    victim = "files/plain.actus.schema.md"
    items[victim] = items[victim] + b"\n# tampered\n"
    with zipfile.ZipFile(pack_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, blob in items.items():
            zf.writestr(name, blob)

    with pytest.raises(ActionError) as excinfo:
        inspect_pack(pack_path)
    assert excinfo.value.code == "action_invalid"
    details = excinfo.value.details or {}
    mismatches = details.get("mismatches") or []
    assert any(m.get("problem") == "md5_mismatch" for m in mismatches), details


def test_inspect_bad_targets_rejected(tmp_path, monkeypatch):
    """反例：不存在的路径 / 非 .actuspack 文件 → param_invalid。"""
    monkeypatch.delenv("ACTUS_REPO_ROOT", raising=False)
    with pytest.raises(ActionError) as e1:
        inspect_pack(str(tmp_path / "no-such.actuspack"))
    assert e1.value.code == "param_invalid"

    not_pack = tmp_path / "not_a_pack.zip"
    not_pack.write_text("junk", encoding="utf-8")
    with pytest.raises(ActionError) as e2:
        inspect_pack(str(not_pack))
    assert e2.value.code == "param_invalid"

    with pytest.raises(ActionError) as e3:
        inspect_dir(str(tmp_path / "no-such-dir"))
    assert e3.value.code == "param_invalid"


def test_inspect_render_human_readable(mixed_dir):
    """人类可读渲染：含来源行 / trust 分布 / secrets ⚠️ 提示 / 完整性行。"""
    report = inspect_pack(pack_actions(str(mixed_dir))["pack_path"])
    text = render_report(report)
    assert "inspect 报告" in text
    assert "trust 分布" in text
    assert "audit" in text
    assert "MY_API_TOKEN" in text, "env 名应呈现（名字不是值）"
    assert _FAKE_SECRET not in text, "渲染层同样不得泄漏凭据值"
    assert "完整性" in text
    assert "⚠️" in text
