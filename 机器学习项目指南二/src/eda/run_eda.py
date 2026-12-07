"""探索性数据分析：回答五个分析问题，产出图表与统计结果。

问题:
  Q1 目标变量 LST 的分布如何？白天与夜间是否同分布？
  Q2 城乡梯度上 LST 是否存在可辨识的差异？
  Q3 地表覆盖构成与 LST 是什么关系？
  Q4 LST 的季节与时间变化有多大？
  Q5 各数据源的覆盖与缺失如何？样本是否均匀？

输出: figures/*.png, docs/eda_results.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import DATA, DOCS, FIGURES

plt.rcParams["font.sans-serif"] = ["PingFang SC", "Hiragino Sans GB",
                                   "Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.dpi"] = 120
plt.rcParams["savefig.bbox"] = "tight"


def load_integrated():
    p_parquet = DATA / "integrated.parquet"
    p_csv = DATA / "integrated.csv"
    if p_parquet.exists():
        return pd.read_parquet(p_parquet)
    if p_csv.exists():
        return pd.read_csv(p_csv)
    # 退化：只用 MODIS
    p = DATA / "modis_lst.csv"
    if p.exists():
        print("  [警告] 未找到整合表，退回使用 modis_lst.csv")
        return pd.read_csv(p)
    raise SystemExit("没有可用数据，请先运行采集与整合")


def q1_distribution(df, res):
    """Q1: LST 分布"""
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    out = {}
    for ax, col, label in [(axes[0], "lst_day_c", "白天 LST"),
                           (axes[1], "lst_night_c", "夜间 LST")]:
        if col not in df.columns:
            ax.set_visible(False)
            continue
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        if s.empty:
            ax.set_visible(False)
            continue
        ax.hist(s, bins=50, color="#4a90c4", edgecolor="white", linewidth=0.5)
        ax.axvline(s.median(), color="#c0392b", ls="--",
                   label=f"中位数 {s.median():.1f}°C")
        ax.set_xlabel(f"{label} (°C)")
        ax.set_ylabel("样本数")
        ax.set_title(f"{label} 分布 (n={len(s)})")
        ax.legend()
        out[col] = {
            "n": int(len(s)),
            "mean": round(float(s.mean()), 2),
            "median": round(float(s.median()), 2),
            "std": round(float(s.std()), 2),
            "min": round(float(s.min()), 2),
            "max": round(float(s.max()), 2),
            "q05": round(float(s.quantile(0.05)), 2),
            "q95": round(float(s.quantile(0.95)), 2),
        }
    fig.suptitle("图1  LST 分布", fontsize=13)
    fig.savefig(FIGURES / "q1_lst_distribution.png")
    plt.close(fig)
    res["Q1_lst_distribution"] = out
    return out


def q2_urban_rural(df, res):
    """Q2: 城乡梯度。用建成区比例划分城区/郊区。"""
    need = ["lst_day_c", "lc_built_frac"]
    if not all(c in df.columns for c in need):
        res["Q2_urban_rural"] = {"skipped": "缺少 lst_day_c 或 lc_built_frac"}
        return None
    d = df.dropna(subset=["lst_day_c", "lc_built_frac"]).copy()
    if d.empty:
        res["Q2_urban_rural"] = {"skipped": "无有效样本"}
        return None

    # 按建成区比例分三组
    d["zone"] = pd.cut(d["lc_built_frac"], [-0.01, 0.1, 0.4, 1.01],
                       labels=["郊区(建成<10%)", "近郊(10-40%)", "城区(>40%)"])

    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    grp = d.groupby("zone", observed=True)["lst_day_c"]
    means = grp.mean()
    counts = grp.size()

    axes[0].bar(range(len(means)), means.values, color="#5b8fb9",
                edgecolor="white")
    axes[0].set_xticks(range(len(means)))
    axes[0].set_xticklabels(means.index, rotation=15, ha="right", fontsize=9)
    axes[0].set_ylabel("平均白天 LST (°C)")
    axes[0].set_title("各建成度分组的平均 LST")
    for i, (m, c) in enumerate(zip(means.values, counts.values)):
        axes[0].text(i, m, f"{m:.1f}\n(n={c})", ha="center", va="bottom",
                     fontsize=8)

    data = [grp.get_group(k).values for k in means.index if k in grp.groups]
    if data:
        axes[1].boxplot(data, labels=[str(i) for i in means.index])
        axes[1].set_xticklabels(means.index, rotation=15, ha="right", fontsize=9)
        axes[1].set_ylabel("白天 LST (°C)")
        axes[1].set_title("分布对比")

    fig.suptitle("图2  城乡梯度上的 LST 差异", fontsize=13)
    fig.savefig(FIGURES / "q2_urban_rural.png")
    plt.close(fig)

    out = {str(k): {"mean_lst": round(float(v), 2), "n": int(counts[k])}
           for k, v in means.items()}
    if len(means) >= 2:
        out["urban_minus_rural"] = round(float(means.iloc[-1] - means.iloc[0]), 2)
    res["Q2_urban_rural"] = out
    return out


def q3_landcover_relation(df, res):
    """Q3: 各地类比例与 LST 的相关性"""
    lc_cols = [c for c in df.columns if c.startswith("lc_") and c.endswith("_frac")]
    if "lst_day_c" not in df.columns or not lc_cols:
        res["Q3_landcover_relation"] = {"skipped": "缺字段"}
        return None
    d = df.dropna(subset=["lst_day_c"])
    d = d[[c for c in lc_cols + ["lst_day_c"] if c in d.columns]]
    d = d.apply(pd.to_numeric, errors="coerce").dropna()
    if len(d) < 5:
        res["Q3_landcover_relation"] = {"skipped": f"样本过少 n={len(d)}"}
        return None

    corr = d.corr()["lst_day_c"].drop("lst_day_c").sort_values()
    corr = corr[corr.abs() > 0.01]

    fig, ax = plt.subplots(figsize=(7, max(3, len(corr) * 0.35)))
    colors = ["#c0392b" if v > 0 else "#27ae60" for v in corr.values]
    ax.barh(range(len(corr)), corr.values, color=colors, edgecolor="white")
    ax.set_yticks(range(len(corr)))
    ax.set_yticklabels([c.replace("lc_", "").replace("_frac", "")
                        for c in corr.index], fontsize=9)
    ax.axvline(0, color="black", lw=0.8)
    ax.set_xlabel("与白天 LST 的皮尔逊相关系数")
    ax.set_title("图3  地表覆盖构成与 LST 的相关性", fontsize=12)
    fig.savefig(FIGURES / "q3_landcover_corr.png")
    plt.close(fig)

    out = {k: round(float(v), 3) for k, v in corr.items()}
    res["Q3_landcover_relation"] = {"correlations": out, "n": int(len(d))}
    return out


def q4_temporal(df, res):
    """Q4: 时间变化"""
    if "date" not in df.columns or "lst_day_c" not in df.columns:
        res["Q4_temporal"] = {"skipped": "缺字段"}
        return None
    d = df.copy()
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    d = d.dropna(subset=["date", "lst_day_c"])
    if d.empty:
        res["Q4_temporal"] = {"skipped": "无有效样本"}
        return None

    daily = d.groupby("date")["lst_day_c"].agg(["mean", "count"]).reset_index()

    fig, ax = plt.subplots(figsize=(10, 4))
    ax.plot(daily["date"], daily["mean"], marker="o", ms=3,
            color="#2c7fb8", lw=1.2)
    ax.set_ylabel("平均白天 LST (°C)")
    ax.set_xlabel("日期")
    ax.set_title(f"图4  LST 时间序列 (共 {len(daily)} 个观测日)", fontsize=12)
    ax.grid(alpha=0.3)
    fig.autofmt_xdate()
    fig.savefig(FIGURES / "q4_temporal.png")
    plt.close(fig)

    out = {
        "n_dates": int(len(daily)),
        "daily_mean_range": [round(float(daily["mean"].min()), 2),
                             round(float(daily["mean"].max()), 2)],
        "daily_mean_std": round(float(daily["mean"].std()), 2),
    }
    if len(daily) >= 3:
        d2 = d.copy()
        d2["month"] = d2["date"].dt.month
        by_month = d2.groupby("month")["lst_day_c"].mean()
        out["monthly_mean"] = {int(k): round(float(v), 2)
                               for k, v in by_month.items()}
    res["Q4_temporal"] = out
    return out


def q5_coverage(df, res):
    """Q5: 数据覆盖与缺失"""
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))

    # 左：各字段缺失率
    miss = df.isna().mean().sort_values(ascending=False)
    miss = miss[miss > 0].head(15)
    if len(miss):
        axes[0].barh(range(len(miss)), miss.values * 100, color="#e67e22",
                     edgecolor="white")
        axes[0].set_yticks(range(len(miss)))
        axes[0].set_yticklabels(miss.index, fontsize=8)
        axes[0].set_xlabel("缺失率 (%)")
        axes[0].set_title("字段缺失率 Top15")
    else:
        axes[0].text(0.5, 0.5, "无缺失", ha="center", va="center")
        axes[0].set_axis_off()

    # 右：每月有效样本数
    if "date" in df.columns:
        d = df.copy()
        d["date"] = pd.to_datetime(d["date"], errors="coerce")
        d = d.dropna(subset=["date"])
        if "lst_day_c" in d.columns:
            d = d.dropna(subset=["lst_day_c"])
        if len(d):
            m = d["date"].dt.to_period("M").value_counts().sort_index()
            axes[1].bar(range(len(m)), m.values, color="#27ae60",
                        edgecolor="white")
            axes[1].set_xticks(range(len(m)))
            axes[1].set_xticklabels([str(x) for x in m.index], rotation=45,
                                    ha="right", fontsize=8)
            axes[1].set_ylabel("有效样本数")
            axes[1].set_title("按月样本覆盖")

    fig.suptitle("图5  数据覆盖与缺失", fontsize=13)
    fig.savefig(FIGURES / "q5_coverage.png")
    plt.close(fig)

    out = {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "top_missing": {k: round(float(v) * 100, 2)
                        for k, v in miss.items()} if len(miss) else {},
    }
    res["Q5_coverage"] = out
    return out


def main():
    print("=" * 78)
    print("探索性数据分析")
    print("=" * 78)
    FIGURES.mkdir(parents=True, exist_ok=True)
    df = load_integrated()
    print(f"数据: {len(df)} 行 x {len(df.columns)} 列")

    res = {}
    print("\nQ1 LST 分布 ...")
    q1_distribution(df, res)
    print("Q2 城乡梯度 ...")
    q2_urban_rural(df, res)
    print("Q3 地表覆盖相关性 ...")
    q3_landcover_relation(df, res)
    print("Q4 时间变化 ...")
    q4_temporal(df, res)
    print("Q5 覆盖与缺失 ...")
    q5_coverage(df, res)

    out = DOCS / "eda_results.json"
    out.write_text(json.dumps(res, ensure_ascii=False, indent=2,
                              default=str), encoding="utf-8")
    print(f"\n结果写入 {out}")
    print(f"图表写入 {FIGURES}")


if __name__ == "__main__":
    main()