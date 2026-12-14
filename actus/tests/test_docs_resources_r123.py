# -*- coding: utf-8 -*-
"""R123 — 随包说明书（skills / MCP 挂载指南）契约测试。

背景：说明书原来在仓库根 `actus/skills` 与 `actus/docs`，**不进 wheel**——
`pip install vools-actus` 的宿主拿不到任何使用说明。现单一真源移入包内
`vools/actus/resources/`，由 `actus docs skill|mount` 提供（含 --path）。
"""
import os

import pytest

import vools.actus.cli as cli


class _NS(object):
    def __init__(self, **kw):
        self.__dict__.update(kw)


def test_skill_resource_exists_in_package():
    p = cli._doc_resource_path('skill')
    assert os.path.isfile(p), p
    assert 'resources' in p.replace(os.sep, '/')
    text = open(p, encoding='utf-8').read()
    assert text.startswith('---') and 'name: actus' in text.split('---')[1]


def test_mount_resource_exists_in_package():
    p = cli._doc_resource_path('mount')
    assert os.path.isfile(p), p
    text = open(p, encoding='utf-8').read()
    assert 'actus config' in text and 'MCP' in text


def test_cli_docs_prints_content(capsys):
    assert cli._cmd_docs(_NS(name='skill', path=False)) == 0
    out = capsys.readouterr().out
    assert 'Actus 动作引擎' in out


def test_cli_docs_path_only(capsys):
    assert cli._cmd_docs(_NS(name='mount', path=True)) == 0
    out = capsys.readouterr().out.strip()
    assert out.endswith('MCP_MOUNT.md') and os.path.isfile(out)
