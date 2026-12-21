#!/usr/bin/env python3
"""一键重跑整条流水线：质量检查 → 整合 → EDA → 候选数据集 → 报告导出。

用法:
    python run_all.py              # 完整流程
    python run_all.py --skip-eda   # 跳过 EDA（图已生成时）

前置条件：data/ 下已有五个数据源的 CSV。
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable

STEPS = [
    ("质量检查", "src/clean/quality_check.py"),
    ("多源整合", "src/integrate/integrate.py"),
    ("探索性分析", "src/eda/run_eda.py"),
    ("候选数据集", "src/datasets/build_candidates.py"),
    ("报告导出", "export_report.py"),
]


def run_step(name, script):
    print("\n" + "=" * 70)
    print(f"▶ {name}  ({script})")
    print("=" * 70)
    t0 = time.time()
    proc = subprocess.run(
        [PY, "-u", str(ROOT / script)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    elapsed = time.time() - t0
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if out:
        print(out)
    if err:
        # 过滤掉 numpy 的常见警告，只保留真正的错误
        lines = [ln for ln in err.split("\n")
                 if "RuntimeWarning" not in ln and ln.strip()]
        if lines:
            print("[stderr]", "\n".join(lines[:20]))
    if proc.returncode != 0:
        print(f"✗ {name} 失败（退出码 {proc.returncode}）")
        return False
    print(f"✓ {name} 完成，用时 {elapsed:.1f}s")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-eda", action="store_true")
    args = ap.parse_args()

    print("=" * 70)
    print("机器学习项目指南二 — 流水线重跑")
    print(f"Python: {PY}")
    print("=" * 70)

    missing = [f for f in ["modis_lst", "weather", "air_quality",
                           "landcover", "dem"]
               if not (ROOT / "data" / f"{f}.csv").exists()]
    if missing:
        print(f"\n警告：以下数据源缺失，相关步骤可能失败：{missing}")
        print("请先运行 src/acquire/ 下的采集脚本。\n")

    for name, script in STEPS:
        if args.skip_eda and "eda" in script:
            print(f"\n跳过 {name}")
            continue
        if not run_step(name, script):
            sys.exit(1)

    print("\n" + "=" * 70)
    print("全部完成")
    print("=" * 70)


if __name__ == "__main__":
    main()