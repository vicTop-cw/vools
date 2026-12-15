# -*- coding: utf-8 -*-
"""打包元数据不变量（W1，PLAN_ecosystem_fix_20261215）。

背景：`[project.optional-dependencies]` 曾全是**精确 pin**（`vools-actus==0.8.0`），
`pip install 'vools[actus]'` 会把引擎**降级**回旧版 —— 比版本漂移更糟。
2026-12-15 改为下限。本组锁住三条不变量，防下一轮手滑改回精确 pin：

1. 任何 extra 条目都**不许**出现 `==`（精确 pin）；
2. 指向生态线/引擎线分发包的条目必须带 `>=` 下限（只写包名 = 不设防）；
3. `all` 的规格必须与各单项 extra **同值**（防 `all` 单独漂移）。

解析用纯文本扫描（不依赖 tomllib —— 本仓测试也要在 py3.6 口径下可跑）。
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYPROJECT = os.path.join(ROOT, "pyproject.toml")

# 这些包是 vools 生态的独立分发件，extras 必须给下限
_ECOSYSTEM_PKGS = (
    "vools-rx", "vools-bridges", "vools-actus",
    "vools-dll32", "vools-xl", "vools-pyk", "vools-rhop",
)


def _extras():
    """{extra: [requirement, ...]} —— 纯文本解析 optional-dependencies 段。"""
    text = open(PYPROJECT, encoding="utf-8").read()
    m = re.search(r"^\[project\.optional-dependencies\]\s*$(.*?)(?=^\[)",
                  text, re.M | re.S)
    assert m, "pyproject.toml 缺少 [project.optional-dependencies] 段"
    body = m.group(1)
    out = {}
    cur = None
    for line in body.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        mm = re.match(r"^([A-Za-z0-9_.\-]+)\s*=\s*\[(.*)$", s)
        if mm:
            cur = mm.group(1)
            out.setdefault(cur, [])
            rest = mm.group(2)
            out[cur] += [a or b for a, b in re.findall(r"'([^']*)'|\"([^\"]*)\"", rest)]
            continue
        if cur is None:
            continue
        if s == "]":
            cur = None
            continue
        found = [a or b for a, b in re.findall(r"'([^']*)'|\"([^\"]*)\"", s)]
        out[cur] += found
    return out


def _norm(spec):
    """`vools-actus>=0.11.2` -> ('vools-actus', '>=0.11.2')"""
    m = re.match(r"^([A-Za-z0-9_.\-]+)\s*(.*)$", spec.strip())
    if not m:
        return spec.strip(), ""
    return m.group(1).lower(), m.group(2).replace(" ", "")


def test_no_exact_pin_in_any_extra():
    """任何 extra 都不许 `==` 精确 pin（会把依赖降级）。"""
    bad = []
    for extra, reqs in _extras().items():
        for r in reqs:
            if "==" in r:
                bad.append("%s: %s" % (extra, r))
    assert not bad, (
        "extras 不允许精确 pin（会把依赖钉回旧版，`vools[actus]` 会降级引擎）：\n  "
        + "\n  ".join(bad)
        + "\n规则见 VERSIONING.md（跨线依赖写下限）；若某包新版确带不动当前 vools，"
          "写 '>=x.y.z,<x.y+1' 并在 pyproject 注释里写理由。")


def test_ecosystem_extras_have_lower_bound():
    """生态件条目必须带 `>=` 下限（只写包名等于不设防）。"""
    missing = []
    for extra, reqs in _extras().items():
        for r in reqs:
            name, tail = _norm(r)
            if name in _ECOSYSTEM_PKGS and not tail.startswith(">="):
                missing.append("%s: %s" % (extra, r))
    assert not missing, "生态件 extra 必须带 >= 下限：\n  " + "\n  ".join(missing)


def test_all_extra_matches_individual_extras():
    """`all` 的规格必须与各单项 extra 同值。"""
    ex = _extras()
    single = {}
    for extra, reqs in ex.items():
        if extra == "all":
            continue
        for r in reqs:
            name, tail = _norm(r)
            if name in _ECOSYSTEM_PKGS:
                single[name] = tail
    allmap = {}
    for r in ex.get("all", []):
        name, tail = _norm(r)
        allmap[name] = tail
    diffs = []
    for name, tail in single.items():
        if name not in allmap:
            diffs.append("%s 不在 all 里" % name)
        elif allmap[name] != tail:
            diffs.append("%s: 单项 %s vs all %s" % (name, tail, allmap[name]))
    assert not diffs, "all 与单项 extra 不一致：\n  " + "\n  ".join(diffs)