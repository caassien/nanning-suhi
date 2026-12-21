@echo off
chcp 65001 >nul
setlocal

REM =====================================================================
REM  南宁城市地表热环境评估系统 —— Windows 一键打包脚本
REM
REM  前提：已安装 Python 3.9-3.12（推荐 3.11），安装时勾选了
REM        "Add python.exe to PATH"
REM
REM  用法：在 04-软件交付\ 目录下双击本文件，或在 cmd 中运行
REM        packaging\build_windows.bat
REM =====================================================================

cd /d "%~dp0.."
echo.
echo ============================================================
echo   南宁城市地表热环境评估系统 - Windows 打包
echo ============================================================
echo   工作目录: %CD%
echo.

REM ---- 1. 检查 Python ----
python --version >nul 2>&1
if errorlevel 1 (
    echo [错误] 找不到 python 命令。
    echo        请安装 Python 3.11 并勾选 "Add python.exe to PATH"
    echo        下载: https://www.python.org/downloads/
    pause
    exit /b 1
)
echo [1/5] Python 版本:
python --version

REM ---- 2. 创建干净的虚拟环境 ----
if not exist ".venv_win" (
    echo [2/5] 创建虚拟环境 .venv_win ...
    python -m venv .venv_win
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败
        pause
        exit /b 1
    )
) else (
    echo [2/5] 复用已有的虚拟环境 .venv_win
)

call .venv_win\Scripts\activate.bat

REM ---- 3. 安装依赖 ----
echo [3/5] 安装依赖（用清华镜像，直连 PyPI 很慢）...
python -m pip install --upgrade pip -q -i https://pypi.tuna.tsinghua.edu.cn/simple
pip install -q -i https://pypi.tuna.tsinghua.edu.cn/simple ^
    numpy matplotlib pyinstaller
if errorlevel 1 (
    echo [错误] 依赖安装失败，请检查网络
    pause
    exit /b 1
)

REM ---- 4. 打包前自检（源码能否正常预测）----
echo [4/5] 源码自检 ...
python app\main.py --selftest
if errorlevel 1 (
    echo.
    echo [错误] 自检未通过，打包出来的程序同样会有问题。
    echo        请把上面的错误信息发给老师/同学排查。
    pause
    exit /b 1
)

REM ---- 5. 打包 ----
echo.
echo [5/5] 开始打包（约 1-3 分钟）...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
pyinstaller packaging\app.spec --noconfirm
if errorlevel 1 (
    echo [错误] 打包失败
    pause
    exit /b 1
)

REM ---- 验证打包产物 ----
echo.
echo 验证打包产物（这一步很关键：验证的是 dist 里的 exe，不是源码）...
python packaging\verify_build.py "dist\NanningSUHI\NanningSUHI.exe"
if errorlevel 1 (
    echo.
    echo ============================================================
    echo   [错误] 打包产物验证失败
    echo ============================================================
    echo   这说明 exe 在别人电脑上很可能也跑不起来，不能直接交。
    echo.
    echo   请按顺序检查:
    echo     1. 杀毒软件是否拦截了 exe（把 dist\NanningSUHI 加白名单）
    echo     2. 直接双击 dist\NanningSUHI\NanningSUHI.exe，看能否打开
    echo     3. 若窗口能开但一预测就报错，把报错信息截图
    echo     4. 把上面完整的输出内容截图发给老师/同学
    echo ============================================================
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   打包完成
echo ============================================================
echo   程序位置: dist\NanningSUHI\NanningSUHI.exe
echo   整个 dist\NanningSUHI 文件夹都要保留，不能只拷 exe
echo.
echo   如需制作安装程序（可选）:
echo     1. 安装 Inno Setup: https://jrsoftware.org/isdl.php
echo     2. 右键 packaging\installer.iss --^> Compile
echo     3. 产物在 dist\NanningSUHI_Setup_v1.0.exe
echo ============================================================
echo.
pause