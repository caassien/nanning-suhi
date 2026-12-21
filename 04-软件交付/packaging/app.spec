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
        # 模型参数与样例文件必须打进去，否则程序启动会报"找不到模型"
        (str(RES / "model_params.json"), "resources"),
        (str(RES / "sample_input.csv"), "resources"),
        (str(RES / "sample_batch.csv"), "resources"),
    ],
    hiddenimports=[
        "numpy",
        "matplotlib.backends.backend_tkagg",
        "PIL",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # 本项目运行时只需要 numpy + matplotlib。
        # 模型是「StandardScaler + Ridge」，已导出为 resources/model_params.json，
        # 由 model_numpy.py 用纯 numpy 计算（与 sklearn 差值 < 1e-14），
        # 因此 sklearn / scipy / pandas / joblib 全部排除，体积可省约 96 MB。
        "sklearn", "scipy", "pandas", "joblib",
        "patsy", "statsmodels",

        # 其他用不到的大包
        "PyQt5", "PyQt6", "PySide2", "PySide6",
        "IPython", "jupyter", "notebook", "pytest",
        "sphinx", "docutils", "babel",
        "matplotlib.tests", "numpy.tests",
        "tkinter.test",
        "lxml", "imageio", "pyarrow",
        # 注意：不能排除 PIL —— matplotlib.colors 导入时硬依赖它。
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