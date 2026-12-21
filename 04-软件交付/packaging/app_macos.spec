# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置（macOS 版，onedir 模式，非单文件）。

用法（在 macOS 上于 04-软件交付/ 目录执行）：
    pyinstaller packaging/app_macos.spec --noconfirm

产物：
    dist/NanningSUHI.app                 # 应用本体（双击可运行）
    dist/NanningSUHI/                    # onedir 目录（.app 内部即用此结构）

为什么是 onedir：
1. 作业明确要求"不能打包成单文件"；
2. 单文件模式每次启动需解压到临时目录，启动慢；
3. onedir 便于做成 .app 包与 .dmg 安装镜像。
"""
from pathlib import Path

APP = Path(SPECPATH).parent / "app"
RES = APP / "resources"

a = Analysis(
    [str(APP / "main.py")],
    pathex=[str(APP)],
    binaries=[],
    datas=[
        # 模型参数与样例必须打进包内，否则启动会报"找不到模型"
        (str(RES / "model_params.json"), "resources"),
        (str(RES / "sample_input.csv"), "resources"),
        (str(RES / "sample_batch.csv"), "resources"),
    ],
    hiddenimports=[
        "numpy",
        "matplotlib.backends.backend_tkagg",
        "tkinter",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # ---- 本项目已完全不用的机器学习/数据处理栈 ----
        # 模型是「StandardScaler + Ridge」，已导出为 JSON 参数，
        # 由 model_numpy.py 用纯 numpy 计算（与 sklearn 结果逐位一致）。
        # 因此 sklearn(22MB) / scipy(56MB) / pandas(18MB) / joblib
        # 可以整体排除，安装包体积从 148MB 降到 40MB 量级。
        "sklearn", "scipy", "pandas", "joblib",
        "patsy", "statsmodels",

        # ---- 排除用不到的大包，控制体积 ----
        "PyQt5", "PyQt6", "PySide2", "PySide6",
        "IPython", "jupyter", "notebook", "pytest",
        "sphinx", "docutils", "babel",
        "matplotlib.tests", "numpy.tests",
        "tkinter.test",
        # 注意：不能排除 PIL —— matplotlib.colors 在导入时硬依赖它
        "lxml", "imageio", "pyarrow",
        "matplotlib.backends.backend_webagg",
        "matplotlib.backends._backend_gtk",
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
    upx=False,
    console=False,          # GUI 程序
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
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

# macOS .app 包：双击可启动，带 Info.plist
app = BUNDLE(
    coll,
    name="NanningSUHI.app",
    icon=None,
    bundle_identifier="com.caassien.nanningsuhi",
    version="1.0.0",
    info_plist={
        "CFBundleName": "南宁城市地表热环境评估系统",
        "CFBundleDisplayName": "南宁地表热环境评估",
        "CFBundleShortVersionString": "1.0",
        "CFBundleVersion": "1.0.0",
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "10.15",
        "NSHumanReadableCopyright": "课程设计 · 刁礼财 2415070130",
    },
)