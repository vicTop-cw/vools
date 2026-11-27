# -*- coding: utf-8 -*-
"""deploy —— 本地文件部署（写 + 备份 + sha256 校验，原子替换 os.replace）的薄别名层。

Clip 格式层退化（计划 §3.5 / T0.5.2）：sha256 转发 vools.crypto.sha256；
目录级单向同步的等价能力在 vools.rhop.sync_folder.sync_folder_once（L186），
本模块不复制其实现、不新增 API。put/delete/list_files 保留 Clip 侧单文件
「覆盖前备份 + 原子替换 + 校验」语义（rhop.sync_folder 无单文件 put 等价物，
差异登记见 tests/clip_parity/CLIP_FORMAT_DEGRADATION.md）。
落点目录 / 备份目录来自参数或 vault 配置，不含部署路径字面量。
"""
from __future__ import absolute_import

import os
import shutil
import tempfile

from . import vault

__all__ = ["put", "delete", "list_files", "sha256"]


def sha256(path):
    """薄别名：文件字节 -> vools.crypto.sha256（不再自建 hashlib 累加器）。"""
    from vools.crypto import sha256 as _crypto_sha256
    with open(path, "rb") as f:
        return _crypto_sha256(f.read())


def put(local_path, target_dir=None, backup_dir=None):
    """写入目标目录：覆盖前备份旧文件 → 临时文件写入 → os.replace → sha256 校验。

    Returns:
        dict(target=..., backup=..., sha256=...)
    """
    target_dir = target_dir or vault.get("share_dir", "")
    if not target_dir:
        raise ValueError("deploy.put: 目标目录未配置（vault.get('share_dir') 为空）")
    if not os.path.isdir(target_dir):
        os.makedirs(target_dir)
    name = os.path.basename(local_path)
    target = os.path.join(target_dir, name)
    backup = ""
    if os.path.isfile(target):
        backup_root = backup_dir or os.path.join(target_dir, "backup")
        if not os.path.isdir(backup_root):
            os.makedirs(backup_root)
        backup = os.path.join(backup_root, name + ".bak")
        os.replace(target, backup)          # 原子备份，覆盖前保留旧文件
    fd, tmp = tempfile.mkstemp(prefix="deploy_", dir=target_dir)
    os.close(fd)
    try:
        with open(local_path, "rb") as src, open(tmp, "wb") as dst:
            shutil.copyfileobj(src, dst)
        expected = sha256(tmp)
        os.replace(tmp, target)             # 原子替换
        if sha256(target) != expected:
            raise RuntimeError("deploy.put: sha256 校验失败: " + target)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return {"target": target, "backup": backup, "sha256": expected}


def delete(name, target_dir=None):
    target_dir = target_dir or vault.get("share_dir", "")
    path = os.path.join(target_dir, os.path.basename(name))
    if os.path.isfile(path):
        os.remove(path)
        return True
    return False


def list_files(target_dir=None):
    target_dir = target_dir or vault.get("share_dir", "")
    if not os.path.isdir(target_dir):
        return []
    return sorted(os.listdir(target_dir))
