"""pack.py —— 把动作目录打包为 `.actuspack` 分发包（R117 W1，future_plan §2 阶段 2）。

职责（薄壳，docs/10 §D 系列约定）：
1. 递归收集源目录**全部文件**（动作文件 + 伴生 .sig 等）——零漂移口径；
2. 复用 indexer.scan_actions 解析动作元数据（不自造第二套解析）；
3. 生成 manifest.json：动作清单（id/version/trust/kind）+ 全文件 md5 清单
   + 来源追溯（git remote + commit，探测失败降级为 dir 形态——§0
   「分发必须有来源追溯，不靠信我」）；
4. 写出 zip 产物（标准库 zipfile，py3.8 兼容，无新依赖）。

本模块不碰凭据、不做签名（MVP 边界，R117 PLAN；remote 形态的
`--require-signature` 属另一条链路）。
"""

__all__ = ['pack_actions', 'PACK_SUFFIX']

import hashlib
import json
import os
import subprocess
import zipfile
from datetime import datetime, timezone

from .constants import is_action_file
from .errors import ActionError

PACK_SUFFIX = '.actuspack'
PACK_VERSION = 1


def _file_md5(path: str) -> str:
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def _git_probe(source_dir: str) -> dict:
    """探测源目录所在 git 仓的 remote/commit（§0 来源追溯）。

    非 git 目录 / git 不可用 / 无 remote → 降级 {'type': 'dir'}，不炸——
    来源追溯是「有则如实带、无则如实缺」，不是硬门槛。
    """
    info = {'type': 'dir', 'path': os.path.abspath(source_dir)}
    try:
        top = subprocess.run(
            ['git', '-C', source_dir, 'rev-parse', '--show-toplevel'],
            capture_output=True, text=True, timeout=15)
        if top.returncode != 0:
            return info
        commit = subprocess.run(
            ['git', '-C', source_dir, 'rev-parse', 'HEAD'],
            capture_output=True, text=True, timeout=15)
        remote = subprocess.run(
            ['git', '-C', source_dir, 'remote', 'get-url', 'origin'],
            capture_output=True, text=True, timeout=15)
        info = {'type': 'git',
                'toplevel': top.stdout.strip(),
                'commit': commit.stdout.strip() if commit.returncode == 0 else None,
                'remote': remote.stdout.strip() if remote.returncode == 0 else None}
        return info
    except (OSError, subprocess.SubprocessError):
        return info


def pack_actions(source_dir: str, output: str = None, name: str = None) -> dict:
    """把动作目录打包为 `.actuspack`。

    参数:
        source_dir: 动作目录（递归收集全部文件）。
        output: 产物路径（缺省 = 父目录下 `<name>.actuspack`）。
        name: 包名（缺省 = 目录名）。

    返回:
        dict: {'status', 'pack_path', 'name', 'action_count', 'file_count',
               'manifest', 'overwrite'}（产物已存在被覆盖时如实标注）。

    异常:
        ActionError('param_invalid')：目录不存在 / 不是目录 / 目录里没有任何
        动作文件。
    """
    if not source_dir or not os.path.isdir(source_dir):
        raise ActionError('param_invalid',
                          '打包源目录不存在或不是目录: %r' % (source_dir,))
    source_dir = os.path.abspath(source_dir)

    name = name or os.path.basename(source_dir.rstrip('\\/')) or 'actions'
    if output is None:
        output = os.path.join(os.path.dirname(source_dir), name + PACK_SUFFIX)
    output = os.path.abspath(output)
    overwrite = os.path.exists(output)

    # ── 收集全部文件（零漂移口径：目录里有什么就打包什么，逐文件 md5）──
    all_files = []
    for root, _dirs, files in os.walk(source_dir):
        for fn in sorted(files):
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, source_dir).replace(os.sep, '/')
            all_files.append((rel, full))

    # ── 复用 scan_actions 解析动作元数据（不自造第二套解析）──
    # use_cache/write_cache=False：打包是只读扫描，不写缓存、不碰真实 _meta。
    from .indexer import scan_actions
    actions = scan_actions(source_dir, validate=False,
                           use_cache=False, write_cache=False)

    action_entries = []
    for aid, a in sorted(actions.items()):
        meta = a.meta or {}
        rel_path = None
        if getattr(a, 'path', None):
            rel_path = os.path.relpath(a.path, source_dir).replace(os.sep, '/')
        action_entries.append({
            'id': aid,
            'version': meta.get('version'),
            'trust': meta.get('trust'),
            'kind': meta.get('kind'),
            'file': rel_path,
        })
    if not action_entries:
        raise ActionError('param_invalid',
                          '源目录里没有任何动作文件（*.actus.md / *.actus.schema.md）: %s'
                          % source_dir)

    # ── 文件 md5 清单（动作文件与伴生文件统一登记）──
    files_manifest = []
    for rel, full in all_files:
        files_manifest.append({
            'path': rel,
            'md5': _file_md5(full),
            'bytes': os.path.getsize(full),
            'is_action': is_action_file(rel),
        })

    manifest = {
        'pack_version': PACK_VERSION,
        'name': name,
        'created_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'source': _git_probe(source_dir),
        'action_count': len(action_entries),
        'file_count': len(files_manifest),
        'actions': action_entries,
        'files': files_manifest,
    }

    os.makedirs(os.path.dirname(output) or '.', exist_ok=True)
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('manifest.json',
                    json.dumps(manifest, ensure_ascii=False, indent=2))
        for rel, full in all_files:
            zf.write(full, 'files/' + rel)

    return {
        'status': 'ok',
        'pack_path': output,
        'name': name,
        'action_count': len(action_entries),
        'file_count': len(files_manifest),
        'manifest': manifest,
        'overwrite': overwrite,
    }
