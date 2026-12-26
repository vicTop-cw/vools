# -*- coding: utf-8 -*-
"""同步 vools/sql/vsql 规范包 -> packages/vsql/vsql 顶层分发镜像。

用法：
    python scripts/sync_vsql_package.py --write   # 同步并写 MIRROR_MANIFEST.json
    python scripts/sync_vsql_package.py --check   # 仅校验，有漂移退出 1

唯一有意差异：mirror 的 emitter.py 使用包内 `_emitter_core`（不由本脚本覆盖）；
`_emitter_core.py` 本身由 `vools/sql/core/emitter.py` 同步并纳入 manifest 校验。
"""
import argparse
import hashlib
import json
import os
import shutil
import sys


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "vools", "sql", "vsql")
MIRROR = os.path.join(ROOT, "packages", "vsql", "vsql")
MANIFEST = os.path.join(ROOT, "packages", "vsql", "MIRROR_MANIFEST.json")
MIRRORED = [
    ("__init__.py", "vools/sql/vsql/__init__.py"),
    ("errors.py", "vools/sql/vsql/errors.py"),
    ("lint.py", "vools/sql/vsql/lint.py"),
    ("ordinals.py", "vools/sql/vsql/ordinals.py"),
    ("parallel.py", "vools/sql/vsql/parallel.py"),
    ("parser.py", "vools/sql/vsql/parser.py"),
    ("plan.py", "vools/sql/vsql/plan.py"),
    ("plan_schema.md", "vools/sql/vsql/plan_schema.md"),
    ("project.py", "vools/sql/vsql/project.py"),
    ("runtime.py", "vools/sql/vsql/runtime.py"),
    ("_emitter_core.py", "vools/sql/core/emitter.py"),
]


def source_path(source_rel):
    return os.path.join(ROOT, *source_rel.split("/"))


def sha256_file(path):
    # 所有镜像文件都是 UTF-8 文本；按 LF 规范化后再哈希，避免 Windows CRLF
    # 工作树生成 manifest、Linux/GitHub Actions LF 检出时误报漂移。
    data = read_normalized(path).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def normalized_size(path):
    return len(read_normalized(path).encode("utf-8"))


def read_normalized(path):
    with open(path, "r", encoding="utf-8", newline="") as f:
        return f.read().replace("\r\n", "\n")


def build_manifest():
    files = []
    for name, source_rel in MIRRORED:
        sp = source_path(source_rel)
        mp = os.path.join(MIRROR, name)
        if not os.path.isfile(sp) or not os.path.isfile(mp):
            raise RuntimeError("missing mirrored file: %s" % name)
        files.append({
            "name": name,
            "source": source_rel,
            "mirror": "packages/vsql/vsql/" + name,
            "source_sha256": sha256_file(sp),
            "mirror_sha256": sha256_file(mp),
            "bytes": normalized_size(sp),
        })
    emitter = os.path.join(MIRROR, "emitter.py")
    etext = read_normalized(emitter)
    return {
        "schema_version": 1,
        "mirrored": files,
        "intentional_diff": {
            "emitter.py": "from ._emitter_core import ... (p3 monolith coexistence)",
            "emitter_uses_bundled_core": "from ._emitter_core import" in etext,
        },
    }


def main(argv=None):
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group()
    g.add_argument("--write", action="store_true", help="同步镜像并写 manifest")
    g.add_argument("--check", action="store_true", help="只校验当前是否一致")
    args = p.parse_args(argv)

    mismatches = []
    for name, source_rel in MIRRORED:
        sp = source_path(source_rel)
        mp = os.path.join(MIRROR, name)
        if not os.path.isfile(sp):
            mismatches.append("source missing: " + name)
            continue
        if not os.path.isfile(mp) or read_normalized(sp) != read_normalized(mp):
            mismatches.append("drift: " + name)
            if args.write:
                shutil.copyfile(sp, mp)

    if args.write:
        bad = [m for m in mismatches if m.startswith("source missing")]
        if bad:
            for m in bad:
                sys.stderr.write(m + "\n")
            return 2
        manifest = build_manifest()
        with open(MANIFEST, "w", encoding="utf-8", newline="\n") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")
        print("synced %d files; manifest=%s" % (len(MIRRORED), MANIFEST))
        return 0

    if mismatches:
        for m in mismatches:
            sys.stderr.write(m + "\n")
        return 1
    manifest = build_manifest()
    if os.path.isfile(MANIFEST):
        with open(MANIFEST, "r", encoding="utf-8") as f:
            old = json.load(f)
        if old != manifest:
            sys.stderr.write("manifest drift: %s\n" % MANIFEST)
            return 1
    else:
        sys.stderr.write("manifest missing: %s\n" % MANIFEST)
        return 1
    print("OK: %d mirrored files match; manifest matches" % len(MIRRORED))
    return 0


if __name__ == "__main__":
    sys.exit(main())
