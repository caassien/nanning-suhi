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
        # 模型与样例必须打进包内，否则启动会报"找不到模型"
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
        "tkinter",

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
        "sklearn.tests",
        "tkinter.test", "unittest", "test",
        # 本项目用不到的重量级依赖
        # 注意：不能排除 pandas.io.* 子模块——pandas.api.typing
        # 在导入时硬依赖 pandas.io.stata 等，排除会导致启动失败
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