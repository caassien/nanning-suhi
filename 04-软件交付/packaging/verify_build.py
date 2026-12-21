#!/usr/bin/env python3
"""打包产物验证脚本 —— 必须验证「实际预测」，不能只验证窗口能打开。

用法：
    # 验证 .app
    python packaging/verify_build.py "dist/NanningSUHI.app/Contents/MacOS/NanningSUHI"

    # 验证 onedir 可执行文件
    python packaging/verify_build.py "dist/NanningSUHI/NanningSUHI"

原理：
    以子进程方式启动打包后的程序，通过环境变量 NANNING_SELFTEST=1
    让程序进入自检模式（不弹窗），依次：
      1. 加载模型
      2. 用样例数据跑一次预测
      3. 检查预测值落在合理区间
    退出码 0 表示全部通过。

为什么需要这个脚本：
    仅"窗口能打开"不足以证明软件可用。首版打包漏掉了 scipy，
    窗口能开但一点预测就报 "No module named 'scipy'"。
"""
import os
import subprocess
import sys
from pathlib import Path


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    exe = Path(sys.argv[1]).resolve()
    if not exe.exists():
        print(f"✗ 找不到可执行文件: {exe}")
        return 2

    print(f"验证目标: {exe}")
    print(f"体积: {_du(exe.parent)}")
    print("-" * 60)

    env = dict(os.environ)
    env["NANNING_SELFTEST"] = "1"
    # 强制子进程输出 UTF-8：Windows 的 cmd 默认是 GBK(936)，
    # 打包进去的中文会变成乱码，导致 "SELFTEST-PASS" 判断失败。
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("PYTHONUTF8", "1")
    try:
        proc = subprocess.run(
            [str(exe), "--selftest"], env=env, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=120
        )
    except subprocess.TimeoutExpired:
        print("✗ 程序超时未退出（120 秒）")
        return 1

    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if out:
        print(out)
    if err:
        print("[stderr]")
        print(err[:2000])

    if proc.returncode == 0 and "SELFTEST-PASS" in out:
        print("-" * 60)
        print("✓ 打包产物验证通过：模型可加载、预测可执行")
        return 0
    print("-" * 60)
    print(f"✗ 验证失败（退出码 {proc.returncode}）")
    return 1


def _du(p: Path) -> str:
    total = sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
    return f"{total / 1024 / 1024:.1f} MB"


if __name__ == "__main__":
    sys.exit(main())