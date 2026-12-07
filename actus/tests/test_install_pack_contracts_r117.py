# -*- coding: utf-8 -*-
"""R117 W3 契约测试——install_from_pack：吃包安装 + 门禁前置 + 配置保护
+ 清单回收零残留。

验收口径（R117 PLAN W3）：W1 产物 → install --pack → 索引可见（动作数
一致）→ uninstall 回收干净（零残留）。
"""
import json
import os
import zipfile

import pytest

from vools.actus.installer import ActionInstaller
from vools.actus.pack import pack_actions

_ACTION_EXEC = """---
id: test.w3.exec
name: W3 Exec
version: 1.0.0
trust: sandbox
kind: exec
entry: main
platform: desktop
description: w3 安装链路测试动作
---

# X

```python #!run tag=main
print("w3")
```
"""

_ACTION_INTERNAL = """---
id: test.w3.internal
name: W3 Internal
version: 1.0.0
trust: sandbox
kind: exec
entry: main
platform: desktop
visibility: internal
description: visibility=internal 的动作（门禁必须拒绝安装）
---

# I

```python #!run tag=main
print("nope")
```
"""


@pytest.fixture
def iso_env(tmp_path, monkeypatch):
    """全隔离：install_dir/cache_dir/config_dir + 清单目录 + ACTUS_REPO_ROOT。"""
    monkeypatch.delenv("ACTUS_REPO_ROOT", raising=False)
    monkeypatch.setenv("ACTUS_INSTALLED_DIR", str(tmp_path / "installed"))
    installer = ActionInstaller(
        install_dir=str(tmp_path / "actions_root"),
        cache_dir=str(tmp_path / "cache"),
        config_dir=str(tmp_path / "config"),
    )
    return {"tmp": tmp_path, "installer": installer}


def _make_pack(tmp_path, files: dict, name="mypack"):
    d = tmp_path / ("src_" + name)
    d.mkdir(exist_ok=True)
    for rel, text in files.items():
        full = d / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(text, encoding="utf-8")
    return pack_actions(str(d), name=name)


def test_install_pack_full_chain(iso_env, tmp_path):
    """核心链：pack → install_from_pack → 索引可见 → uninstall 回收零残留。"""
    pack_res = _make_pack(tmp_path, {"one.actus.schema.md": _ACTION_EXEC})
    inst = iso_env["installer"]

    result = inst.install_from_pack(pack_res["pack_path"])
    assert result["status"] == "ok", result
    target = result["path"]
    # 布局对齐 git 形态：动作镜像在 target/actions/ 下（build_from_directory
    # 只扫 <root>/actions/，清单/后续索引才能看见）
    assert os.path.isfile(os.path.join(target, "actions", "one.actus.schema.md"))
    assert result["action_count"] == 1
    assert result["actions"] == ["test.w3.exec"]
    assert result["record_url"], "record_url 必须回传（uninstall 回收同键）"

    # 索引可见：显式 actions_dir 扫安装目录，动作数一致
    from vools.actus.indexer import scan_actions
    actions = scan_actions(target, validate=False, use_cache=False,
                           write_cache=False)
    assert "test.w3.exec" in actions

    # 清单可查
    from vools.actus import registry as registry_mod
    reg = registry_mod.ActionRegistry(cache_dir=iso_env["installer"]._cache_dir)
    manifest = reg.load_manifest(result["record_url"])
    assert manifest is not None
    assert any(a["id"] == "test.w3.exec" for a in manifest["actions"])

    # uninstall 回收零残留（name 形态：清单按 local_path 命中即可回收；
    # url 形态对 pack 路径的安装名推导不一致——pack 安装名来自 manifest['name']
    # 而 _url_to_install_name(pack 路径) 会带 .actuspack 后缀，已登记已知边界）
    un = inst.uninstall(name=result["name"])
    assert un.get("status") == "ok", un
    assert un.get("manifest_removed") is True, un
    assert not os.path.exists(target), "卸载后安装目录必须清掉"


def test_install_pack_rejects_tampered(iso_env, tmp_path):
    """篡改包 → 体检层拦截，target 不落盘（先体检后安装）。"""
    pack_path = _make_pack(tmp_path, {"one.actus.schema.md": _ACTION_EXEC})["pack_path"]

    with zipfile.ZipFile(pack_path) as zf:
        items = {n: zf.read(n) for n in zf.namelist()}
    items["files/one.actus.schema.md"] += b"\n<!-- tampered -->\n"
    with zipfile.ZipFile(pack_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for n, blob in items.items():
            zf.writestr(n, blob)

    result = iso_env["installer"].install_from_pack(pack_path)
    assert result.get("status") == "error", result
    assert "不一致" in (result.get("message") or "") or "完整" in (result.get("message") or "")
    assert not os.path.exists(os.path.join(
        iso_env["installer"]._install_dir, "mypack")), "拒绝时不得落盘"


def test_install_pack_visibility_gate_before_write(iso_env, tmp_path):
    """门禁前置：包内含 visibility=internal 动作 → 拒绝且 target 零落盘
    （与 git 形态同哲学：装完再判等于先落盘再拒绝）。"""
    pack_res = _make_pack(tmp_path, {"bad.actus.schema.md": _ACTION_INTERNAL},
                          name="gatedpack")
    result = iso_env["installer"].install_from_pack(pack_res["pack_path"])
    assert result.get("status") == "error", result
    assert result.get("code") == "visibility_denied", result
    assert not os.path.exists(os.path.join(
        iso_env["installer"]._install_dir, "gatedpack")), "门禁拒绝时不得落盘"


def test_install_pack_preserves_user_configs(iso_env, tmp_path):
    """配置保护：预置用户手改的 .actus.scope → 重装 → 保留（不静默丢失）。"""
    pack_res = _make_pack(tmp_path, {"one.actus.schema.md": _ACTION_EXEC})
    inst = iso_env["installer"]

    first = inst.install_from_pack(pack_res["pack_path"])
    assert first["status"] == "ok"
    target = first["path"]
    user_scope = os.path.join(target, ".actus.scope")
    with open(user_scope, "w", encoding="utf-8") as f:
        f.write("user-custom-scope")

    second = inst.install_from_pack(pack_res["pack_path"])
    assert second["status"] == "ok"
    assert second.get("overwrite") is not False, "重装应如实标注覆盖"
    with open(user_scope, "r", encoding="utf-8") as f:
        assert f.read() == "user-custom-scope", "用户手改的 .actus.scope 不得丢失"
