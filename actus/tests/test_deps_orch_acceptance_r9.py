# -*- coding: utf-8 -*-
"""R9 / T0r2.2.1 — deps 语义与编排验收强制（future_plan §3 #7）回归。

背景
----
future_plan §3 #7 落地状态原为 🔶：「语义写入 docs/47 §5；引擎层依赖图校验
沿用 analyze_graph，**编排验收未强制**」。语言层探针实测：``kind=bundle``
既不列 deps、也不给 members/target 时，``validate_action`` 返回 []、
``analyze_graph`` 返回 {}，动作全程绿灯；直到
``executor._execute_bundle_kind`` 才以 ``param_invalid`` 拒绝。

本文件锁定修复后的契约：
  * 空编排（bundle 无任何执行目标）→ validate_action 真实错误；
  * deps / members / target 任一非空 → 放行（兼容 executor 的 members 真源，
    不误伤 e2e 的 members-only bundle）；
  * 普通带 deps 动作（非 bundle）→ 不引入新错误（Ω-gate 仍只是 notice）；
  * 图级校验（缺失依赖 / 循环依赖）行为不变。

隔离：本地源码 bootstrap（_ai_local_bootstrap）+ 纯函数调用，不写仓库。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _ai_local_bootstrap  # noqa: E402
_ai_local_bootstrap.install()

from vools.actus import validate as V  # noqa: E402
from vools.actus.model import Action  # noqa: E402


def _action(meta=None, blocks=None, path=None, body=""):
    return Action(meta=dict(meta or {}), path=path or "/tmp/x.actus.md",
                  sha256="", blocks=list(blocks or []), body=body)


def _block(language="python", tag=("main",), code="print(1)"):
    return {"index": 0, "language": language, "tag": list(tag),
            "directives": {"tag": ",".join(tag)}, "code": code}


def _bundle_meta(extra=None):
    meta = {"id": "demo.bundle", "name": "Bundle", "version": "1.0.0",
            "trust": "sandbox", "platform": "desktop", "kind": "bundle"}
    meta.update(extra or {})
    return meta


def _real_errors(errors):
    """只取真实错误（runtime:/warning: 提示不算 invalid）。"""
    return V.split_validation(errors)[0]


# ---------------------------------------------------------------------------
# 1. 漏洞复现：空编排必须被 validate 打回
# ---------------------------------------------------------------------------

def test_empty_bundle_is_rejected_by_validate_action():
    """退步：空 bundle 重新全程绿灯 → 索引/MCP 目录把空编排当可用资产。

    断言：validate_action 返回真实错误，且错误点名 deps/members/target 与 #7。
    """
    errors = V.validate_action(_action(_bundle_meta()), check_index=False)
    real = _real_errors(errors)
    assert real, "空 bundle 未被 validate 打回（#7 编排验收未强制回归）"
    assert any(e.startswith("deps:") for e in real), real
    assert any("bundle" in e and ("deps" in e and "members" in e) for e in real), real


def test_check_orchestration_targets_empty_bundle_direct():
    """直接校验新增判定函数：空目标报错，非 bundle 放行。"""
    errs = V.check_orchestration_targets(_action(_bundle_meta()))
    assert errs and errs[0].startswith("deps:"), errs

    non_bundle = _action({"id": "demo.exec", "name": "E", "version": "1.0.0",
                          "trust": "sandbox", "platform": "desktop",
                          "kind": "exec", "deps": ["demo.a"]})
    assert V.check_orchestration_targets(non_bundle) == []


# ---------------------------------------------------------------------------
# 2. 兼容性：三种目标声明任一非空即放行（不误伤 members-only bundle）
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("extra", [
    {"deps": ["demo.a", "demo.b"]},        # #7 规范真源：动作间依赖 / execute 目标
    {"members": ["demo.a"]},                # executor 成员清单真源（list）
    {"members": "demo.a, demo.b ,"},        # executor 接受的逗号串形态
    {"target": "demo.only"},                # executor 的 target 回退形态
])
def test_bundle_with_any_target_passes(extra):
    """e2e 样例（tests/test_kind_family_e2e.py::BUNDLE_ACTION）用 members 而非
    deps —— 强制 deps 会误伤合法成员清单编排。断言任一目标字段非空即无错。
    """
    action = _action(_bundle_meta(extra))
    assert _real_errors(V.validate_action(action, check_index=False)) == []


def test_bundle_with_deps_not_in_index_still_passes_single_validation():
    """单动作校验只查「声明了目标」，不查目标存在性（存在性由 analyze_graph
    在图级负责）。deps 指向未索引动作不该在单动作层判红。
    """
    action = _action(_bundle_meta({"deps": ["demo.not_indexed"]}))
    assert V.check_orchestration_targets(action) == []


# ---------------------------------------------------------------------------
# 3. 普通带 deps 动作（非 bundle）：不引入新错误
# ---------------------------------------------------------------------------

def test_non_bundle_deps_has_no_orchestration_error():
    """docs/47 §5：普通 deps 动作缺 Ω-gate 契约只是 notice，不判失败。
    新的编排目标规则只约束 kind=bundle，不得误伤普通依赖声明。
    """
    meta = {"id": "demo.exec", "name": "Exec", "version": "1.0.0",
            "trust": "sandbox", "platform": "desktop", "kind": "exec",
            "entry": "main", "deps": ["demo.a"]}
    action = _action(meta, [_block()])
    real = _real_errors(V.validate_action(action, check_index=False))
    assert real == [], real
    # Ω-gate 仍以 notice 形式存在（governance_notices），不是真实错误
    notices = V.governance_notices(meta)
    assert any("Ω-gate" in n for n in notices), notices


# ---------------------------------------------------------------------------
# 4. 图级校验未变（analyze_graph 锁）
# ---------------------------------------------------------------------------

def test_analyze_graph_unchanged_for_missing_and_cycle():
    """#7 落地口径「图校验沿用 analyze_graph」——本轮不改图级语义。
    断言：缺失依赖 / 环判定仍准确，且空 bundle（无 deps）图级仍为干净。
    """
    empty = _action(_bundle_meta())
    assert V.analyze_graph({"demo.bundle": empty}) == {}

    missing = _action(_bundle_meta({"deps": ["demo.absent"]}))
    issues = V.analyze_graph({"demo.bundle": missing})
    assert issues["demo.bundle"]["code"] == "dependency_missing", issues

    a = _action({"id": "demo.a", "name": "A", "version": "1.0.0",
                 "trust": "sandbox", "platform": "desktop", "deps": ["demo.b"]})
    b = _action({"id": "demo.b", "name": "B", "version": "1.0.0",
                 "trust": "sandbox", "platform": "desktop", "deps": ["demo.a"]})
    issues = V.analyze_graph({"demo.a": a, "demo.b": b})
    assert issues["demo.a"]["code"] == "dependency_cycle", issues
    assert issues["demo.b"]["code"] == "dependency_cycle", issues
