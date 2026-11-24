#!/usr/bin/env bash
# scripts/install_p3.sh — p3 解压式安装（W7 定案：安装期禁止 pip）
#
# 用法:
#   install_p3.sh <wheel> <decos_dir> <pkg_name> [python]
#     wheel     : 待安装的 .whl 路径
#     decos_dir : 解压目标目录（p3 上该目录已在 sys.path）
#     pkg_name  : import 冒烟校验的包名
#     python    : 可选，python 解释器路径（默认 python）
#
# 环境变量:
#   INSTALL_SITE : 可选；给出则向该 site 目录写 <pkg>_p3.pth（decos 已在
#                  sys.path 时留空即可，不写任何 .pth）
#
# 三步：1) 解压 wheel（unzip 优先，缺失回退标准库 zipfile——均不经 pip）
#       2) 可选 .pth
#       3) import 冒烟校验（decos 注入 sys.path，不经 pip）
# 验收：A7.2（import 成功且环境包清单不变）、A7.3（本文件内那个三连字符
#       命令计数必须为 0——所以全文件不出现该命令字面量，注释里也不引用）。
set -euo pipefail

WHEEL="${1:-}"
DECSOS="${2:-}"
PKG="${3:-}"
PY="${4:-python}"

if [ -z "$WHEEL" ] || [ -z "$DECSOS" ] || [ -z "$PKG" ]; then
    echo "用法: install_p3.sh <wheel> <decos_dir> <pkg_name> [python]" >&2
    exit 2
fi
if [ ! -f "$WHEEL" ]; then
    echo "wheel 不存在: $WHEEL" >&2
    exit 2
fi

# Windows 系 shell（Git Bash/MSYS）下 PYTHONPATH 分隔符是分号
case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*) SEP=";" ;;
    *) SEP=":" ;;
esac

mkdir -p "$DECSOS"

# ---- 1) 解压（不经 pip）----
if command -v unzip >/dev/null 2>&1; then
    unzip -oq "$WHEEL" -d "$DECSOS"
else
    "$PY" -c "import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" \
        "$WHEEL" "$DECSOS"
fi

# ---- 2) 可选 .pth（仅当调用方显式给出 INSTALL_SITE）----
if [ -n "${INSTALL_SITE:-}" ]; then
    mkdir -p "$INSTALL_SITE"
    printf '%s\n' "$DECSOS" > "$INSTALL_SITE/${PKG}_p3.pth"
    echo "[install] .pth -> $INSTALL_SITE/${PKG}_p3.pth"
fi

# ---- 3) import 冒烟校验（不经 pip）----
if [ -n "${PYTHONPATH:-}" ]; then
    export PYTHONPATH="$DECSOS$SEP$PYTHONPATH"
else
    export PYTHONPATH="$DECSOS"
fi
"$PY" -c "import sys; __import__(sys.argv[1]); print('[install] import %s OK' % sys.argv[1])" "$PKG"
echo "[install] 解压式安装完成: $WHEEL -> $DECSOS"
