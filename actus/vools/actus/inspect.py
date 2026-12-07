"""inspect.py —— 读 .actuspack / 动作目录，输出可信任分发前的体检报告
（R117 W2，future_plan §2 阶段 2：「inspect 输出人类可读的信任/权限/成本提示」）。

职责（薄壳）：
1. 双输入：`.actuspack` 产物（zip 内 manifest.json + files/）或动作目录；
2. 逐动作解析 cfg 元数据——复用 `strip_frontmatter + parse_cfg` 既有手势
   （list_templates 同款），不自造第二套解析；
3. 报告字段：trust / permissions / platform / args 形态 / **secrets 声明
   （只报 env 注入形态的名字，值一律不读不展示——§0 不靠信我，也不泄密）** /
   languages（成本提示的运行时依赖面）/ md5 完整性（包内文件 vs manifest）；
4. 双形态：dict 返回（CLI --json 直接序列化）+ 人类可读渲染在 CLI 层。

安全红线：本模块**永不**读取或回传 secrets 的值——只呈现 `{'env': 'X'}`
声明形态；测试锚锁定报告序列化结果中不含任何凭据值形态。
"""

__all__ = ['inspect_pack', 'inspect_dir', 'render_report']

import hashlib
import json
import os
import zipfile
from collections import Counter

from .constants import is_action_file
from .errors import ActionError
from .pack import PACK_SUFFIX


def _secrets_decl(meta: dict) -> list:
    """提取 secrets 声明的 env 形态——只留 {'env': ...} 名字，其他键丢弃。

    cfg 里的 secrets 可能带 provider/description 等；报告统一收敛为
    env 名列表的 dict 形态，杜绝把任何非名字字段透传出去。
    """
    decls = []
    for s in (meta.get('secrets') or []):
        if isinstance(s, dict) and s.get('env'):
            decls.append({'env': str(s['env'])})
        elif isinstance(s, str) and s.strip():
            # 字符串形态的声明（裸 env 名）
            decls.append({'env': s.strip()})
    return decls


def _digest_bytes(raw: bytes) -> str:
    return hashlib.md5(raw).hexdigest()


def _build_report(target: str, name: str, source: dict,
                  actions_meta: list, files_list: list,
                  integrity: dict) -> dict:
    """汇总报告结构（pack 与目录共用）。"""
    trust_dist = Counter(str(a.get('trust')) for a in actions_meta)
    kind_dist = Counter(str(a.get('kind')) for a in actions_meta)
    langs = Counter()
    for a in actions_meta:
        for l in (a.get('languages') or []):
            langs[str(l)] += 1
    secrets_actions = [a['id'] for a in actions_meta if a.get('secrets')]
    return {
        'status': 'ok',
        'target': target,
        'name': name,
        'source': source,
        'summary': {
            'action_count': len(actions_meta),
            'file_count': len(files_list),
            'trust_distribution': dict(trust_dist),
            'kind_distribution': dict(kind_dist),
            'languages': dict(langs),
            'actions_with_secrets_decl': len(secrets_actions),
        },
        'actions': actions_meta,
        'integrity': integrity,
        'warnings': [],
    }


def _inspect_action_files(read_bytes, files_list: list) -> list:
    """逐动作解析报告条目。

    解析手势：动作文件解到临时目录（**保留 rel 文件名**——`.actus.schema.md`
    后缀决定格式分支，model.parse_cfg_from_file 按「后缀优先 + 内容兜底」
    选 YAML/# !cfg 解析链），走完整解析链后清理——不自造第二套解析。
    """
    import tempfile
    actions_meta = []
    tmp_root = tempfile.mkdtemp(prefix="actus_inspect_")
    try:
        for f in files_list:
            rel = f['path']
            if not is_action_file(rel):
                continue
            raw = read_bytes(rel)
            if raw is None:
                continue
            # 临时落盘保留原文件名（rel 可能含子目录，先建父目录）
            tmp_file = os.path.join(tmp_root, rel.replace('/', os.sep))
            os.makedirs(os.path.dirname(tmp_file) or tmp_root, exist_ok=True)
            with open(tmp_file, 'wb') as fh:
                fh.write(raw)
            try:
                from .model import parse_cfg_from_file
                action = parse_cfg_from_file(tmp_file)
                meta = dict(action.meta or {})
            except Exception:
                # 解析失败如实标注，不中断整包体检（坏一个文件不至于全盲）
                actions_meta.append({'file': rel, 'parse_error': True})
                continue

            def _as_list(v):
                """YAML 单值形态归一：`platform: desktop` 是字符串，
                报告统一为列表（消费方不需要区分单值/列表两种形态）。"""
                if v is None or v == []:
                    return []
                if isinstance(v, str):
                    return [v]
                return list(v)

            actions_meta.append({
                'id': meta.get('id'),
                'version': meta.get('version'),
                'trust': meta.get('trust'),
                'kind': meta.get('kind'),
                'description': meta.get('description'),
                'permissions': _as_list(meta.get('permissions')),
                'platform': _as_list(meta.get('platform')),
                'args': meta.get('args') or {},
                'secrets': _secrets_decl(meta),
                'languages': _as_list(meta.get('languages')),
                'entry': meta.get('entry'),
                'file': rel,
                'md5': _digest_bytes(raw),
            })
    finally:
        import shutil
        shutil.rmtree(tmp_root, ignore_errors=True)
    return actions_meta


def inspect_pack(pack_path: str) -> dict:
    """体检 .actuspack 产物。

    异常:
        ActionError('param_invalid')：文件不存在 / 后缀不是 .actuspack /
        zip 里缺 manifest.json。
        ActionError('action_invalid')：manifest 与包内文件完整性不一致
        （md5 对不上——分发前就该拦下，§0 不靠信我）。
    """
    if not pack_path or not os.path.isfile(pack_path):
        raise ActionError('param_invalid', '包文件不存在: %r' % (pack_path,))
    if not pack_path.endswith(PACK_SUFFIX):
        raise ActionError('param_invalid',
                          '不是 .actuspack 产物（后缀不符）: %s' % pack_path)

    with zipfile.ZipFile(pack_path) as zf:
        names = zf.namelist()
        if 'manifest.json' not in names:
            raise ActionError('param_invalid',
                              '包内缺 manifest.json（不是合法 .actuspack）: %s'
                              % pack_path)
        manifest = json.loads(zf.read('manifest.json').decode('utf-8'))
        files_list = manifest.get('files') or []

        # ── 完整性：包内文件逐个与 manifest md5 对账（§0 不靠信我）──
        mismatches = []
        for f in files_list:
            arc = 'files/' + f['path']
            if arc not in names:
                mismatches.append({'path': f['path'], 'problem': 'missing'})
                continue
            actual = _digest_bytes(zf.read(arc))
            if actual != f.get('md5'):
                mismatches.append({'path': f['path'], 'problem': 'md5_mismatch',
                                   'manifest_md5': f.get('md5'),
                                   'actual_md5': actual})
        if mismatches:
            raise ActionError(
                'action_invalid',
                '包完整性校验失败（manifest 与包内文件不一致）: %d 处'
                % len(mismatches),
                details={'mismatches': mismatches})

        actions_meta = _inspect_action_files(
            lambda rel: zf.read('files/' + rel) if ('files/' + rel) in names else None,
            files_list)

    return _build_report(os.path.abspath(pack_path),
                         manifest.get('name'), manifest.get('source') or {},
                         actions_meta, files_list,
                         {'checked': len(files_list), 'mismatches': 0})


def inspect_dir(source_dir: str) -> dict:
    """体检动作目录（与 pack 同构的元数据面，用于分发前自检）。"""
    if not source_dir or not os.path.isdir(source_dir):
        raise ActionError('param_invalid', '目录不存在或不是目录: %r' % (source_dir,))
    source_dir = os.path.abspath(source_dir)

    files_list = []
    for root, _dirs, files in os.walk(source_dir):
        for fn in sorted(files):
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, source_dir).replace(os.sep, '/')
            files_list.append({'path': rel,
                               'md5': _file_md5(full),
                               'bytes': os.path.getsize(full)})

    actions_meta = _inspect_action_files(
        lambda rel: open(os.path.join(source_dir, rel), 'rb').read()
        if os.path.isfile(os.path.join(source_dir, rel)) else None,
        files_list)

    from .pack import _git_probe
    return _build_report(source_dir,
                         os.path.basename(source_dir.rstrip('\\/')),
                         _git_probe(source_dir),
                         actions_meta, files_list,
                         {'checked': len(files_list), 'mismatches': 0})


def _file_md5(path: str) -> str:
    import hashlib as _h
    h = _h.md5()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def render_report(report: dict) -> str:
    """人类可读渲染（CLI 默认形态；--json 走调用方直接序列化）。"""
    lines = []
    s = report.get('summary') or {}
    src = report.get('source') or {}
    lines.append('📋 inspect 报告: %s' % (report.get('name'),))
    lines.append('   目标: %s' % (report.get('target'),))
    if src.get('type') == 'git':
        lines.append('   来源: git %s @ %s' % (src.get('remote') or '(无 remote)',
                                               (src.get('commit') or '')[:12]))
    else:
        lines.append('   来源: 目录 %s' % (src.get('path'),))
    lines.append('   动作: %d 个 / 文件: %d 个' % (
        s.get('action_count', 0), s.get('file_count', 0)))
    lines.append('   trust 分布: %s' % (s.get('trust_distribution'),))
    lines.append('   kind 分布: %s' % (s.get('kind_distribution'),))
    if s.get('languages'):
        lines.append('   运行时依赖面（成本提示）: %s' % (s.get('languages'),))
    n_secrets = s.get('actions_with_secrets_decl') or 0
    if n_secrets:
        lines.append('   ⚠️ %d 个动作声明了 secrets（env 注入形态，值不展示）:' % n_secrets)
        for a in report.get('actions') or []:
            if a.get('secrets'):
                envs = ', '.join('env=%s' % d['env'] for d in a['secrets'])
                lines.append('      - %s: %s' % (a.get('id'), envs))
    for a in report.get('actions') or []:
        lines.append('   · %s [%s/%s] perms=%s platform=%s' % (
            a.get('id'), a.get('trust'), a.get('kind'),
            ','.join(a.get('permissions') or []) or '-',
            ','.join(a.get('platform') or []) or '-'))
    integ = report.get('integrity') or {}
    lines.append('   完整性: %d 文件已对账 / %d 处不一致'
                 % (integ.get('checked', 0), integ.get('mismatches', 0)))
    for w in report.get('warnings') or []:
        lines.append('   ⚠️ %s' % w)
    return '\n'.join(lines)
