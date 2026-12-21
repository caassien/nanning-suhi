# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置（onedir 模式，非单文件）。

用法（在 Windows 上，于 04-软件交付/ 目录执行）：
    pip install pyinstaller
    pyinstaller packaging/app.spec --noconfirm

产物：dist/NanningSUHI/NanningSUHI.exe 及依赖目录

为什么必须用 onedir 而不是单文件：
1. 作业明确要求"不能打包成单文件"；
2. 单文件模式每次启动都要解压到临时目录，启动慢；
3. onedir 便于 Inno Setup 制作标准安装包。
"""
from pathlib import Path

# APP 目录 = spec 文件的上一级
APP = Path(SPECPATH).parent / "app"
RES = APP / "resources"

a = Analysis(
    [str(APP / "main.py")],
    pathex=[str(APP)],
    binaries=[],
    datas=[
        # 模型与样例文件必须打进去，否则程序启动会报"找不到模型"
        (str(RES / "final_model.joblib"), "resources"),
        (str(RES / "sample_input.csv"), "resources"),
        (str(RES / "sample_batch.csv"), "resources"),
    ],
    hiddenimports=[
        "sklearn.linear_model",
        "sklearn.pipeline",
        "sklearn.preprocessing",
        "sklearn.utils._typedefs",
        "sklearn.utils._heap",
        "sklearn.utils._sorting",
        "sklearn.utils._vector_sentinel",
        "joblib",
        "pandas",
        "numpy",
        "matplotlib.backends.backend_tkagg",
        "PIL",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # 排除用不到的大包，控制体积
        "scipy", "PyQt5", "PyQt6", "PySide2", "PySide6",
        "IPython", "jupyter", "notebook", "pytest",
        "sphinx", "docutils", "babel",
        "matplotlib.tests", "numpy.tests", "pandas.tests",
        "sklearn.tests", "sklearn.externals",
        "tkinter.test", "unittest",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NanningSUHI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,              # UPX 容易被杀软误报，关闭
    console=False,          # GUI 程序，不显示控制台
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,              # 如有 icon.ico 可改为 str(APP.parent / "packaging" / "icon.ico")
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="NanningSUHI",
)