# -*- coding: utf-8 -*-
"""R119 — MCP 挂载配置（actus config）契约测试。

验收：任何宿主两步挂载的前提是「配置块本身可启动」——
1. JSON 块可解析且结构为 mcpServers.<name>.{command,args,env}；
2. `args` 必须是 `-m vools.actus.cli mcp`（旧实现写 `-m actus` 启动必炸）；
3. `env.PYTHONPATH` 同时含 vools 仓根与 actus 根（命名空间扩展两处）；
4. `env.ACTUS_REPO_ROOT` 存在且指向有 actions/ 的目录；
5. 九类 client 全覆盖（含 loomy/workbuddy/trae/hermes/generic）。
"""
import json
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOOLS_ROOT = os.path.dirname(ROOT)
ACTUS_ROOT = ROOT
PY = sys.executable

CLIENTS = ["claude", "cursor", "cline", "vscode", "loomy", "workbuddy",
           "trae", "hermes", "generic"]


def _run_config(client, *extra):
    env = dict(os.environ)
    env.pop("PYTHONNOUSERSITE", None)
    env["PYTHONPATH"] = VOOLS_ROOT + os.pathsep + ACTUS_ROOT
    env["PYTHONUTF8"] = "1"
    p = subprocess.run([PY, "-m", "vools.actus.cli", "config", client] + list(extra),
                       capture_output=True, text=True, encoding="utf-8",
                       env=env, timeout=120)
    assert p.returncode == 0, p.stderr
    return p.stdout


def _extract_block(text):
    m = re.search(r"```json\n(.*?)\n```", text, re.S)
    assert m, "输出缺少 ```json 配置块:\n" + text[:400]
    return json.loads(m.group(1))


@pytest.mark.parametrize("client", CLIENTS)
def test_config_all_clients_emit_launchable_block(client):
    text = _run_config(client)
    block = _extract_block(text)
    server = block["mcpServers"]["actus"]
    assert server["args"] == ["-m", "vools.actus.cli", "mcp"], \
        "args 必须是 -m vools.actus.cli mcp（旧 -m actus 启动必炸）"
    assert os.path.isfile(server["command"]), "command 必须是存在的解释器路径"
    env = server["env"]
    paths = env["PYTHONPATH"].split(os.pathsep)
    assert os.path.normcase(VOOLS_ROOT) in [os.path.normcase(p) for p in paths]
    assert os.path.normcase(ACTUS_ROOT) in [os.path.normcase(p) for p in paths]
    assert env.get("PYTHONUTF8") == "1"
    repo = env.get("ACTUS_REPO_ROOT")
    assert repo and os.path.isdir(os.path.join(repo, "actions")), \
        "ACTUS_REPO_ROOT 必须指向含 actions/ 的目录（否则只看到种子动作）"


def test_config_repo_root_override(tmp_path):
    """--repo-root 覆盖生效（团队指向自己的动作仓）。"""
    repo = tmp_path / "MyActus"
    (repo / "actions").mkdir(parents=True)
    block = _extract_block(_run_config("generic", "--repo-root", str(repo)))
    env = block["mcpServers"]["actus"]["env"]
    assert os.path.normcase(env["ACTUS_REPO_ROOT"]) == os.path.normcase(str(repo))