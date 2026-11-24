# -*- coding: utf-8 -*-
"""A8.3 判据：docs/MODULES.md 与代码 __all__ 一致（脚本比对）。

口径：AST 静态提取 6 个模块的 __all__ 字面量；从 MODULES.md 的
`公开符号（N）：s1, s2, ...` 行解析文档符号集合；两者集合必须相等。
不 import 模块（避免 pyspark/pandas 依赖），纯静态，py3.6 兼容。

用法：python scripts/check_modules_doc.py [repo_root]
"""
from __future__ import print_function

import ast
import os
import re
import sys

# 模块 -> (源码相对路径, 文档中章节标题)
MODULES = [
    ("vools.data.pack", "vools/data/pack.py", "vools.data.pack"),
    ("vools.sql.vsql", "vools/sql/vsql/__init__.py", "vools.sql.vsql"),
    ("vools.db.look_upon", "vools/db/look_upon.py", "vools.db.look_upon"),
    ("vools.pyk.vkit", "pyk/vools/pyk/vkit.py", "vools.pyk.vkit"),
    ("vools.pyk.tb_meta", "pyk/vools/pyk/tb_meta.py", "vools.pyk.tb_meta"),
    ("vools.pyk.json_udfs", "pyk/vools/pyk/json_udfs.py", "vools.pyk.json_udfs"),
]
DOC = "docs/MODULES.md"
SYM_RE = re.compile(r"公开符号（\d+）：([^\n]+)")


def code_all(path):
    with open(path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            getattr(t, "id", None) == "__all__" for t in node.targets
        ):
            return list(ast.literal_eval(node.value))
    return None


def main(argv):
    root = os.path.abspath(argv[0]) if argv else os.getcwd()
    doc_path = os.path.join(root, DOC)
    if not os.path.isfile(doc_path):
        print("FAIL A8.3: 文档不存在 " + doc_path)
        return 2
    with open(doc_path, "r", encoding="utf-8") as fh:
        doc = fh.read()

    # 按章节切分：## <module> ... 到下一个 ## 前
    sections = {}
    parts = re.split(r"(?m)^##\s+", doc)
    for part in parts[1:]:
        title = part.splitlines()[0].strip()
        sections[title] = part

    errors = []
    checked = 0
    for modname, relpath, doc_title in MODULES:
        src = os.path.join(root, relpath)
        if not os.path.isfile(src):
            errors.append(modname + " 源码不存在 " + relpath)
            continue
        call = code_all(src)
        if call is None:
            errors.append(modname + " 无 __all__")
            continue
        if doc_title not in sections:
            errors.append(modname + " 文档缺章节 ## " + doc_title)
            continue
        m = SYM_RE.search(sections[doc_title])
        if not m:
            errors.append(modname + " 文档缺『公开符号』行")
            continue
        doc_syms = set(
            s.strip().strip("`") for s in m.group(1).split(",") if s.strip()
        )
        code_syms = set(call)
        if doc_syms != code_syms:
            only_code = sorted(code_syms - doc_syms)
            only_doc = sorted(doc_syms - code_syms)
            errors.append(
                "%s 符号不一致: 仅代码=%s 仅文档=%s" % (modname, only_code, only_doc)
            )
        checked += 1

    if errors:
        print("FAIL A8.3: " + "; ".join(errors))
        return 3
    print("OK A8.3: docs/MODULES.md 与 %d 个模块 __all__ 逐字符号一致" % checked)
    print("DOC=" + doc_path)
    for modname, _, _ in MODULES:
        print("  " + modname + " OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
