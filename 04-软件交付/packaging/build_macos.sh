#!/usr/bin/env bash
# =====================================================================
#  南宁城市地表热环境评估系统 —— macOS 一键打包脚本
#
#  前提：已装 Homebrew 的 Python 3.12 + python-tk
#        brew install python@3.12 python-tk@3.12
#
#  用法：在 04-软件交付/ 目录执行
#        bash packaging/build_macos.sh
# =====================================================================
set -euo pipefail

cd "$(dirname "$0")/.."
ROOT="$PWD"
echo "============================================================"
echo "  南宁城市地表热环境评估系统 - macOS 打包"
echo "============================================================"
echo "  工作目录: $ROOT"
echo

# ---- 1. 检查 Python 与 Tk 版本 ----
PY=/opt/homebrew/bin/python3.12
if [ ! -x "$PY" ]; then
    echo "[错误] 找不到 $PY"
    echo "       请先执行: brew install python@3.12 python-tk@3.12"
    exit 1
fi

TK_VER=$("$PY" -c "import tkinter; print(tkinter.TkVersion)")
echo "[1/6] Python: $("$PY" --version), Tk: $TK_VER"

# Tk 8.5 在 macOS 15+ 会导致窗口空白，这是本项目踩过的最深的坑
case "$TK_VER" in
    8.5)
        echo "[错误] Tk 版本是 8.5，在 macOS 15 之后会导致窗口一片空白。"
        echo "       请执行: brew install python-tk@3.12"
        exit 1
        ;;
esac

# ---- 2. 创建虚拟环境 ----
if [ ! -d ".venv312" ]; then
    echo "[2/6] 创建虚拟环境 .venv312 ..."
    "$PY" -m venv .venv312
else
    echo "[2/6] 复用已有的虚拟环境 .venv312"
fi
# shellcheck disable=SC1091
source .venv312/bin/activate

# ---- 3. 安装依赖 ----
echo "[3/6] 安装依赖（用清华镜像）..."
pip install -q --upgrade pip -i https://pypi.tuna.tsinghua.edu.cn/simple
pip install -q -i https://pypi.tuna.tsinghua.edu.cn/simple \
    numpy matplotlib pyinstaller

# ---- 4. 源码自检 ----
echo "[4/6] 源码自检 ..."
python app/main.py --selftest

# ---- 5. 打包 ----
echo
echo "[5/6] 开始打包（约 1-3 分钟）..."
rm -rf build dist
python -m PyInstaller packaging/app_macos.spec --noconfirm --log-level WARN

# ---- 6. 验证打包产物 ----
echo
echo "[6/6] 验证打包产物 ..."
python packaging/verify_build.py "dist/NanningSUHI.app/Contents/MacOS/NanningSUHI"

# ---- 生成 dmg ----
echo
echo "生成 dmg 安装镜像 ..."
rm -f NanningSUHI-1.0.dmg
hdiutil create -volname "南宁城市地表热环境评估系统" \
    -srcfolder dist/NanningSUHI.app -ov -format UDZO NanningSUHI-1.0.dmg >/dev/null

echo
echo "============================================================"
echo "  打包完成"
echo "============================================================"
echo "  应用包: dist/NanningSUHI.app   $(du -sh dist/NanningSUHI.app | cut -f1)"
echo "  安装镜像: NanningSUHI-1.0.dmg   $(du -sh NanningSUHI-1.0.dmg | cut -f1)"
echo
echo "  安装方式: 双击 dmg，把 NanningSUHI.app 拖进「应用程序」"
echo "============================================================"