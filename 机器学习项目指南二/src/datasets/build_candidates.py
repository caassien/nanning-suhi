"""构建至少五套有实质差异的候选数据集，并输出对比表。

每套方案的差异必须来自 EDA 的发现，而不是随意切分。

输出:
  data/ds_*.parquet        各候选数据集
  docs/candidates_table.csv/json  对比表
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from common import DATA, DOCS


def load():
    for name in ["integrated.parquet", "integrated.csv"]:
        p = DATA / name
        if p.exists():
            return pd.read_parquet(p) if name.endswith("parquet") else pd.read_csv(p)
    raise SystemExit("缺少整合数据")


def to_dt(s):
    return pd.to_datetime(s, errors="coerce")


def describe(name, df, note, basis, target="lst_day_c"):
    n = len(df)
    out = {
        "name": name,
        "note": note,
        "basis": basis,
        "rows": n,
        "cols": len(df.columns),
        "grids": int(df["grid_id"].nunique()) if "grid_id" in df else 0,
        "dates": int(df["date"].nunique()) if "date" in df else 0,
    }
    if target in df.columns:
        s = pd.to_numeric(df[target], errors="coerce").dropna()
        out["target_n"] = int(len(s))
        if len(s):
            out["target_mean"] = round(float(s.mean()), 2)
            out["target_std"] = round(float(s.std()), 2)
            out["target_min"] = round(float(s.min()), 2)
            out["target_max"] = round(float(s.max()), 2)
    return out


def main():
    print("=" * 78)
    print("构建候选数据集")
    print("=" * 78)
    df = load()
    df["date_dt"] = to_dt(df["date"])
    print(f"整合数据 {len(df)} 行 x {len(df.columns)} 列")

    candidates = {}

    # ---- A: 全量，白天 LST，所有可用特征 ----
    a = df.dropna(subset=["lst_day_c"]).copy()
    candidates["A_全量白天"] = (a, "全部可用观测，白天 LST",
                                "最全的样本，作为对照上限")

    # ---- B: 全量，夜间 LST ----
    b = df.dropna(subset=["lst_night_c"]).copy()
    b["target"] = b["lst_night_c"]
    candidates["B_全量夜间"] = (b, "全部可用观测，夜间 LST",
                                "夜间 LST 受地表属性驱动更纯粹，云影响小")

    # ---- C: 旱季样本（EDA Q4/Q5：雨季缺失严重）----
    c = df.dropna(subset=["lst_day_c"]).copy()
    if len(c):
        c["month"] = c["date_dt"].dt.month
        c = c[c["month"].isin([10, 11, 12, 1, 2, 3])]
    candidates["C_旱季白天"] = (c, "仅旱季月份(10-3月)，白天 LST",
                                "EDA 发现雨季云掩蔽导致样本极度不均，旱季更均衡")

    # ---- D: 高质量样本（无 QC 波段时改用晴空代理指标）----
    # 本阶段为规避 HTTP 429 未采集 MODIS QC 波段，qc_day 整列为空，
    # 无法用 QC 筛选。改用"云量低 + 降水少"作为晴空代理。
    d = df.dropna(subset=["lst_day_c"]).copy()
    if "qc_day" in d.columns:
        qc = pd.to_numeric(d["qc_day"], errors="coerce")
        d = d[qc.notna() & (qc < 64)]
    if len(d) == 0:
        d = df.dropna(subset=["lst_day_c"]).copy()
        if "cloud_cover_mean" in d.columns:
            cloud = pd.to_numeric(d["cloud_cover_mean"], errors="coerce")
            d = d[cloud.notna() & (cloud < 30)]
        if "precipitation_sum" in d.columns:
            rain = pd.to_numeric(d["precipitation_sum"], errors="coerce")
            d = d[rain.notna() & (rain < 0.5)]
        note = "晴空代理：云量<30% 且无降水（QC 波段未采集）"
        basis = "无 QC 时用云量与降水近似筛选晴空样本，减少云污染"
    else:
        note = "QC<64 的高置信度样本，白天 LST"
        basis = "排除低质量像元，降低云污染与算法失效影响"
    candidates["D_高质量QC"] = (d, note, basis)

    # ---- E: 低海拔子集（控制高程混淆）----
    e = df.dropna(subset=["lst_day_c"]).copy()
    if "elev_mean" in e.columns:
        e = e[pd.to_numeric(e["elev_mean"], errors="coerce") < 300]
    candidates["E_低海拔"] = (e, "高程<300m，白天 LST",
                              "EDA 证明高程会伪造城乡温差，限制高程消除混淆")

    # ---- F: 仅城区梯度（保留城乡对比能力）----
    f = df.dropna(subset=["lst_day_c"]).copy()
    if "lc_built_frac" in f.columns:
        bf = pd.to_numeric(f["lc_built_frac"], errors="coerce")
        f = f[bf.notna()]
        f = f[(bf >= 0.05)]
    candidates["F_城区及近郊"] = (f, "建成区比例≥5%，白天 LST",
                                  "聚焦热岛核心区，减少远郊噪声样本")

    # ---- G: 单平台（Terra）----
    g = df.dropna(subset=["lst_day_c"]).copy()
    if "platform" in g.columns:
        g = g[g["platform"] == "Terra"]
    candidates["G_单平台Terra"] = (g, "仅 Terra 平台，白天 LST",
                                   "EDA 发现双平台过境时间不同会引入系统偏差，单平台消除该效应")

    # ---- H: 单平台单季节（最纯净）----
    h = df.dropna(subset=["lst_day_c"]).copy()
    if "platform" in h.columns:
        h = h[h["platform"] == "Terra"]
    if len(h):
        h["month"] = h["date_dt"].dt.month
        h = h[h["month"].isin([10, 11, 12])]
    candidates["H_Terra旱季"] = (h, "Terra 平台 + 旱季 10-12 月",
                                 "同时消除平台偏差和云季偏差，最干净的对照集")

    table = []
    for name, (sub, note, basis) in candidates.items():
        sub = sub.drop(columns=[c for c in ["date_dt", "month"]
                                if c in sub.columns])
        info = describe(name, sub, note, basis)
        table.append(info)
        # 落盘
        try:
            sub.to_parquet(DATA / f"ds_{name.split('_')[0]}.parquet", index=False)
        except Exception:  # noqa: BLE001
            sub.to_csv(DATA / f"ds_{name.split('_')[0]}.csv", index=False)
        print(f"  {name:16s} {info['rows']:6d} 行  "
              f"格点 {info['grids']:3d}  日期 {info['dates']:3d}  "
              f"目标均值 {info.get('target_mean')}")

    tdf = pd.DataFrame(table)
    tdf.to_csv(DOCS / "candidates_table.csv", index=False)
    (DOCS / "candidates_table.json").write_text(
        json.dumps(table, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")
    print(f"\n对比表写入 {DOCS / 'candidates_table.csv'}")


if __name__ == "__main__":
    main()