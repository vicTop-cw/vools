# -*- coding: utf-8 -*-
"""actus/tests/test_error_codes_r6_indexer.py — 剩余无测试引用错误码·第二批（indexer 模块）。

覆盖：dependency_issues。
真实构造两个互相依赖的 .actus.schema.md 动作 → build_index 的依赖图分析发现环
→ 索引里出现 dependency_graph.code='dependency_issues'。只内存构建（write=False），
不写真实仓库 _meta。
py3.8+ 口径：只用标准库 + pytest。
"""
import pytest

import _ai_local_bootstrap  # noqa: F401
_ai_local_bootstrap.install()

from vools.actus.indexer import build_index  # noqa: E402


SCHEMA = """---
id: r6.{aid}
name: R6 {aid}
version: 1.0.0
trust: sandbox
kind: exec
entry: main
platform: desktop
description: R6 依赖图测试动作 {aid}
deps: [{deps}]
---

# {aid}

```python #!run tag=main
print("{aid}")
```
"""


class TestDependencyIssuesR6:
    def test_dependency_issues_on_cycle(self, tmp_path, monkeypatch):
        """两个动作互相依赖 → 索引 dependency_graph.code == dependency_issues。"""
        actions_dir = tmp_path / 'actions'
        actions_dir.mkdir()
        (actions_dir / 'a.actus.schema.md').write_text(
            SCHEMA.format(aid='a', deps='r6.b'), encoding='utf-8', newline='')
        (actions_dir / 'b.actus.schema.md').write_text(
            SCHEMA.format(aid='b', deps='r6.a'), encoding='utf-8', newline='')

        monkeypatch.setenv('ACTUS_REPO_ROOT', str(tmp_path))
        meta = tmp_path / 'meta'
        monkeypatch.setenv('ACTUS_META_DIR', str(meta))

        index = build_index(actions_dir=str(actions_dir), meta_dir=str(meta),
                            write=False, write_cache=False)
        graph = index['dependency_graph']
        assert graph['code'] == 'dependency_issues'
        assert 'dependency_cycle' in graph['codes']
        assert set(graph['affected']) >= {'r6.a', 'r6.b'}
        assert graph['count'] >= 2
