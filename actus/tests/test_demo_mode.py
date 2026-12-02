# -*- coding: utf-8 -*-
"""阶段3：demo 演示模式的回归。

ACTUS_REFACTOR_PLAN §3.3/§3.4：demo 动作走「演示模式（执行并展开源码）」，
全部代码块默认视为 only-code 展开。
"""
from vools.actus.executor import _attach_demo_expansion
from vools.actus.model import Action


def _demo_action(blocks):
    return Action(meta={"id": "myapp.demo", "name": "demo", "version": "1.0.0",
                        "trust": "sandbox", "kind": "demo", "platform": "desktop"},
                  path="", sha256="", blocks=blocks)


def test_demo_expansion_attaches_every_block():
    action = _demo_action([
        {"language": "python", "tags": ["main"], "source": 'print("entry")'},
        {"language": "python", "tags": [], "source": 'print("helper")'},
    ])
    result = {"status": "ok", "data": {"result": "ran"}}
    out = _attach_demo_expansion(result, action)
    assert out["status"] == "ok"
    demo = out["data"]["demo"]
    assert demo["block_count"] == 2
    assert demo["expanded"][0]["only_code"] is True
    assert demo["expanded"][0]["source"] == 'print("entry")'
    assert demo["expanded"][0]["language"] == "python"
    assert demo["expanded"][1]["tags"] == []


def test_demo_expansion_skips_blocks_without_source():
    action = _demo_action([
        {"language": "python", "tags": ["main"], "source": "print(1)"},
        {"language": "markdown", "tags": [], "source": ""},
    ])
    out = _attach_demo_expansion({"status": "ok", "data": {}}, action)
    assert out["data"]["demo"]["block_count"] == 1


def test_demo_expansion_tolerates_non_dict_data():
    """data 不是 dict 时不应炸（出参形态可能变化）。"""
    action = _demo_action([{"language": "python", "tags": [], "source": "x"}])
    out = _attach_demo_expansion({"status": "failed", "data": None}, action)
    assert out["status"] == "failed"


def test_demo_kind_runs_exec_path_and_attaches(monkeypatch):
    """dispatch 层：**有 entry** 的 demo 必须走 execute（执行入口块）并附加展开内容。

    2026-12-02 语义收紧后：只有带 entry 入口块的 demo 才进入演示模式递归；
    无 entry 的文档型 demo 走 demo_not_executable（见下一条测试）。
    """
    from vools.actus import executor as ex
    from vools.actus import indexer

    demo = _demo_action([{"language": "python", "tags": ["main"], "source": 'print("hi")'}])
    demo.meta["entry"] = "main"  # 有入口块的 demo 才走演示模式递归（新契约）

    class _FakeRef:
        path = "fake.actus.schema.md"

    monkeypatch.setattr(indexer, "get_action", lambda aid, d=None: _FakeRef())
    monkeypatch.setattr(ex, "load_and_validate", lambda p: demo)

    calls = []

    def fake_execute(action_id, params=None, **kw):
        calls.append(action_id)
        return {"status": "ok", "data": {"result": "ran"}}

    # 关键：先把真 execute 存下来，再打桩——否则下面调的就是 fake 自己，
    # 真 execute（含 kind 分派）根本不会跑。
    real_execute = ex.execute
    monkeypatch.setattr(ex, "execute", fake_execute)
    result = real_execute("myapp.demo", {})
    assert result["status"] == "ok"
    assert calls == ["myapp.demo"], "demo 应先执行入口块"
    assert result["data"]["demo"]["block_count"] == 1


def test_demo_without_entry_fails_semantically(monkeypatch):
    """无 entry 的文档型 demo（如 calculator.demo）被 run → 语义化 failed +
    demo_not_executable，不再炸 KeyError('entry') 被兜成 internal。

    鉴别力（修复前实现必红的构造）：旧代码无 entry 直接递归 exec 路径，
    在 action.entry property（model.py 直接下标取 meta['entry']）上抛
    KeyError，最终 error.code == 'internal'——本断言必红。
    新契约三要点：①code=demo_not_executable；②message 点名主动作指引；
    ③data.demo 仍附代码块展开（demo 的价值就是展示形态）。
    """
    from vools.actus import executor as ex
    from vools.actus import indexer

    # 无 entry 的文档型 demo（与 calculator.demo.actus.md 同形态）
    demo = _demo_action([{"language": "python", "tags": [], "source": 'print("doc")'}])

    class _FakeRef:
        path = "fake.actus.schema.md"

    monkeypatch.setattr(indexer, "get_action", lambda aid, d=None: _FakeRef())
    monkeypatch.setattr(ex, "load_and_validate", lambda p: demo)

    calls = []

    def fake_execute(action_id, params=None, **kw):
        calls.append(action_id)
        return {"status": "ok", "data": {"result": "ran"}}

    real_execute = ex.execute
    monkeypatch.setattr(ex, "execute", fake_execute)
    result = real_execute("myapp.demo", {})

    assert result["status"] == "failed"
    error = result["error"]
    assert error["code"] == "demo_not_executable", error
    assert "不可执行" in error["message"]
    assert "主动作" in error["message"], "message 必须点名 demo: 字段指向的主动作指引"
    assert error["details"]["kind"] == "demo"
    assert calls == [], "无 entry 的 demo 不得递归执行任何代码"
    # 代码块展开仍要附上（demo 的展示价值不因不可执行而丢失）
    assert result["data"]["demo"]["block_count"] == 1
    assert result["data"]["demo"]["expanded"][0]["only_code"] is True
