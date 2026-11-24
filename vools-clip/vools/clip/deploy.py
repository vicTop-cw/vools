# -*- coding: utf-8 -*-
"""deploy —— 本地文件部署（写 + 备份 + sha256 校验，原子替换 os.replace）。

落点目录 / 备份目录来自参数或 vault 配置，不含部署路径字面量。
"""
from __future__ import absolute_import

import hashlib
import os
import shutil
import tempfile

from . import vault

__all__ = ["put", "delete", "list_files", "sha256"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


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
