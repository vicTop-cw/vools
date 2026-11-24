# -*- coding: utf-8 -*-
"""A7.5 判据：wheel 内无账号密码类字面量 + 依赖声明下界对齐 p3。

检查项：
1) wheel 全部文本成员中 `victor`（大小写不敏感）零命中（作者邮箱不进 METADATA）；
2) 无明文 DSN / 密码字面量（jdbc:postgresql://host 带非 localhost、password=非空、
   PG_PASSWORD_PLAIN 非空等）；
3) METADATA 依赖声明：vools 为硬依赖，pyspark/pandas/numpy 仅在 spark extra，
   且 pandas>=0.22 / numpy>=1.14（p3 实际版本，不触发升级）。

py3.6 兼容：无 f-string / walrus / capture_output。
用法：python check_wheel_credentials.py <wheel-path>
"""
from __future__ import print_function

import os
import re
import sys
import zipfile


def fail(msg):
    print("FAIL: " + msg)
    return 1


def main(argv):
    if len(argv) < 1:
        print("usage: check_wheel_credentials.py <wheel-path>")
        return 2
    wheel = os.path.abspath(argv[0])
    if not os.path.isfile(wheel):
        print("wheel not found: " + wheel)
        return 2

    texts = {}
    with zipfile.ZipFile(wheel) as zf:
        for n in zf.namelist():
            try:
                texts[n] = zf.read(n).decode("utf-8")
            except (UnicodeDecodeError, KeyError):
                pass

    # 1) victor 零命中（含 METADATA 的 Author-email）
    hits = []
    for n, t in texts.items():
        for i, line in enumerate(t.splitlines(), 1):
            if "victor" in line.lower():
                hits.append((n, i, line.strip()))
    if hits:
        return fail("wheel 内出现 victor 字面量 %d 处: %s" % (len(hits), hits[:5]))

    # 2) 明文 DSN / 密码：jdbc 指向非 localhost/127.0.0.1，或 password=非空
    secret_hits = []
    for n, t in texts.items():
        for i, line in enumerate(t.splitlines(), 1):
            low = line.lower()
            if "jdbc:postgresql://" in low:
                # 允许 localhost / 127.0.0.1 / default_db 占位
                if not re.search(r"jdbc:postgresql://(localhost|127\.0\.0\.1)", low):
                    secret_hits.append((n, i, "明文 DSN: " + line.strip()))
            # 只抓「写死的字符串字面量」：password = 'xxx' / "xxx" 且 xxx 非空。
            # 排除：解包赋值 `u,p = f()`、动态取值 os.environ.get / dct.get / pg_credentials、
            # 空串、类型注解、文档字符串里的说明文字。
            m = re.search(r"\bpassword\s*=\s*(['\"])(.*?)\1", line)
            if m and m.group(2).strip():
                val = m.group(2).strip().lower()
                if val not in ("", "none", "null"):
                    secret_hits.append((n, i, "明文 password 字面量: " + line.strip()))
    if secret_hits:
        return fail("发现明文凭据 %d 处: %s" % (len(secret_hits), secret_hits[:5]))

    # 3) METADATA 依赖声明
    meta_name = [n for n in texts if n.endswith(".dist-info/METADATA")]
    if not meta_name:
        return fail("wheel 缺少 METADATA")
    meta = texts[meta_name[0]]
    reqs = [ln for ln in meta.splitlines() if ln.startswith("Requires-Dist:")]
    req_blob = "\n".join(reqs)

    def has(pattern):
        return re.search(pattern, req_blob) is not None

    errors = []
    if not has(r"vools>=0\.9\.0(?!;)"):
        errors.append("vools 非硬依赖或下界不符")
    if not has(r"pandas>=0\.22;"):
        errors.append("pandas 下界非 >=0.22（须在 spark extra）")
    if not has(r"numpy>=1\.14;"):
        errors.append("numpy 下界非 >=1.14（须在 spark extra）")
    if has(r"pandas>=0\.24") or has(r"numpy>=1\.16"):
        errors.append("仍存在旧依赖下界 0.24/1.16")
    if errors:
        return fail("依赖声明不符: " + "; ".join(errors))

    print("OK A7.5: wheel 无 victor / 无明文凭据，依赖下界对齐 p3")
    print("WHEEL=" + wheel)
    print("VICTOR_HITS=0")
    print("SECRET_HITS=0")
    print("REQUIRES_DIST=" + repr(reqs))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
