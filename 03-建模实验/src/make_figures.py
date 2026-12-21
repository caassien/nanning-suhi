"""生成建模报告的图表。"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
warnings.filterwarnings("ignore")

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common_model import FIGURES, load, split

plt.rcParams["font.sans-serif"] = ["PingFang SC", "Hiragino Sans GB",
                                   "Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.dpi"] = 120
plt.rcParams["savefig.bbox"] = "tight"

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "results"


def fig_model_compare():
    df = pd.read_csv(RES / "step2_model_comparison.csv")
    df = df.sort_values("验证RMSE")
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2))
    colors = ["#95a5a6" if "参照" in t else "#2c7fb8" for t in df["类型"]]
    axes[0].barh(range(len(df)), df["验证RMSE"], color=colors)
    axes[0].set_yticks(range(len(df)))
    axes[0].set_yticklabels(df["方法"], fontsize=9)
    axes[0].set_xlabel("验证 RMSE (°C)")
    axes[0].set_title("各方法验证 RMSE（灰=参照，蓝=ML）")
    axes[0].invert_yaxis()
    for i, v in enumerate(df["验证RMSE"]):
        axes[0].text(v, i, f" {v:.2f}", va="center", fontsize=8)

    axes[1].barh(range(len(df)), df["验证R2_within"], color=colors)
    axes[1].set_yticks(range(len(df)))
    axes[1].set_yticklabels(df["方法"], fontsize=9)
    axes[1].set_xlabel("验证 R2_within（日内空间解释力）")
    axes[1].set_title("各方法空间解释力")
    axes[1].invert_yaxis()
    axes[1].axvline(0, color="black", lw=0.8)
    for i, v in enumerate(df["验证R2_within"]):
        axes[1].text(v, i, f" {v:.2f}", va="center", fontsize=8)
    fig.suptitle("图1  初始模型比较", fontsize=13)
    fig.savefig(FIGURES / "fig1_model_compare.png")
    plt.close(fig)


def fig_schemes():
    df = pd.read_csv(RES / "step4_schemes.csv")
    fig, ax = plt.subplots(figsize=(9, 4))
    x = np.arange(len(df))
    ax.bar(x - 0.2, df["验证RMSE"], 0.4, label="RMSE", color="#2c7fb8")
    ax2 = ax.twinx()
    ax2.bar(x + 0.2, df["验证R2_within"], 0.4, label="R2_within",
            color="#e67e22")
    ax.set_xticks(x)
    ax.set_xticklabels(df["方案"], rotation=20, ha="right", fontsize=8)
    ax.set_ylabel("RMSE (°C)")
    ax2.set_ylabel("R2_within")
    ax.set_title("图2  数据方案比较", fontsize=12)
    lines1, labels1 = ax.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax.legend(lines1 + lines2, labels1 + labels2, loc="upper left", fontsize=8)
    fig.savefig(FIGURES / "fig2_schemes.png")
    plt.close(fig)


def fig_pred_scatter():
    """最终模型的预测散点与残差。"""
    import joblib
    bundle = joblib.load(ROOT / "models" / "final_model.joblib")
    df = load("ds_A")
    tr, te = split(df)
    te = te.copy()
    te["_doy"] = pd.to_datetime(te["date"]).dt.dayofyear
    feats = bundle["features"]
    X = te[[f for f in feats if f in te.columns]].copy()
    for c in X.columns:
        if X[c].isna().any():
            X[c] = X[c].fillna(X[c].median())
    y = te["lst_day_c"].to_numpy()
    p = bundle["model"].predict(X)

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    axes[0].scatter(y, p, s=4, alpha=0.25, color="#2c7fb8")
    lim = [min(y.min(), p.min()), max(y.max(), p.max())]
    axes[0].plot(lim, lim, "r--", lw=1.2, label="1:1")
    axes[0].set_xlabel("实测 LST (°C)")
    axes[0].set_ylabel("预测 LST (°C)")
    axes[0].set_title("预测 vs 实测")
    axes[0].legend()

    resid = y - p
    axes[1].scatter(p, resid, s=4, alpha=0.25, color="#c0392b")
    axes[1].axhline(0, color="black", lw=1)
    axes[1].axhline(resid.mean(), color="#e67e22", ls="--", lw=1.2,
                    label=f"平均偏差 {resid.mean():+.2f}")
    axes[1].set_xlabel("预测 LST (°C)")
    axes[1].set_ylabel("残差 (°C)")
    axes[1].set_title("残差分布")
    axes[1].legend()
    fig.suptitle("图3  最终模型预测表现", fontsize=13)
    fig.savefig(FIGURES / "fig3_prediction.png")
    plt.close(fig)


def fig_importance():
    p = RES / "feature_importance.csv"
    if not p.exists():
        return
    df = pd.read_csv(p, index_col=0).sort_values("importance")
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.barh(range(len(df)), df["importance"], color="#2c7fb8")
    ax.set_yticks(range(len(df)))
    ax.set_yticklabels(df.index, fontsize=8)
    ax.set_xlabel("标准化系数绝对值")
    ax.set_title("图4  特征重要性（最终模型）", fontsize=12)
    fig.savefig(FIGURES / "fig4_importance.png")
    plt.close(fig)


def fig_stability():
    df = pd.read_csv(RES / "step7_stability.csv")
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for name, g in df.groupby("方案"):
        axes[0].plot(g["种子"].astype(str), g["RMSE"], "o-", label=name)
        axes[1].plot(g["种子"].astype(str), g["R2_within"], "o-", label=name)
    axes[0].set_ylabel("RMSE (°C)")
    axes[0].set_title("不同随机种子下的 RMSE")
    axes[0].legend(fontsize=8)
    axes[1].set_ylabel("R2_within")
    axes[1].set_title("不同随机种子下的空间解释力")
    axes[1].legend(fontsize=8)
    fig.suptitle("图5  稳定性检验", fontsize=13)
    fig.savefig(FIGURES / "fig5_stability.png")
    plt.close(fig)


def fig_improvement():
    df = pd.read_csv(RES / "step6_improvements.csv")
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    x = np.arange(len(df))
    axes[0].bar(x, df["验证RMSE"], color="#2c7fb8")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(df["方案"], rotation=15, ha="right", fontsize=8)
    axes[0].set_ylabel("验证 RMSE (°C)")
    axes[0].set_title("改进前后 RMSE")
    for i, v in enumerate(df["验证RMSE"]):
        axes[0].text(i, v, f"{v:.2f}", ha="center", va="bottom", fontsize=8)

    axes[1].bar(x, df["验证Bias"], color=["#c0392b" if v < 0 else "#27ae60"
                                          for v in df["验证Bias"]])
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(df["方案"], rotation=15, ha="right", fontsize=8)
    axes[1].set_ylabel("验证 Bias (°C)")
    axes[1].set_title("改进前后偏差（越接近 0 越好）")
    axes[1].axhline(0, color="black", lw=0.8)
    fig.suptitle("图6  模型改进效果", fontsize=13)
    fig.savefig(FIGURES / "fig6_improvement.png")
    plt.close(fig)


def main():
    FIGURES.mkdir(exist_ok=True)
    print("生成图表 ...")
    for fn, name in [(fig_model_compare, "图1 模型比较"),
                     (fig_schemes, "图2 数据方案"),
                     (fig_pred_scatter, "图3 预测表现"),
                     (fig_importance, "图4 特征重要性"),
                     (fig_stability, "图5 稳定性"),
                     (fig_improvement, "图6 改进效果")]:
        try:
            fn()
            print(f"  ✓ {name}")
        except Exception as exc:  # noqa: BLE001
            print(f"  ✗ {name}: {type(exc).__name__} {exc}")
    print(f"输出目录 {FIGURES}")


if __name__ == "__main__":
    main()