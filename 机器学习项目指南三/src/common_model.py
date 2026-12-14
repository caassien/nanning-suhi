"""建模公共模块：数据加载、特征定义、划分、评价指标。

设计要点
--------
1. 目标泄漏防护：lst_night_c 是同一天夜间观测，与白天目标相关 0.644，
   绝不能作为特征。FORBIDDEN 列在加载时直接剔除。
2. 特征分组：地表静态属性 / 气象条件 / 地形，便于做"数据方案比较"。
3. 划分：按日期时间外推，测试集日期严格晚于训练集。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA2 = ROOT.parent / "机器学习项目指南二" / "data"
DATA = ROOT / "results"
MODELS = ROOT / "models"
FIGURES = ROOT / "figures"
DOCS = ROOT / "docs"
for d in (DATA, MODELS, FIGURES, DOCS):
    d.mkdir(parents=True, exist_ok=True)

TARGET = "lst_day_c"

# 绝对不能进特征：目标本身、同日夜间观测（泄漏）、标识与坐标
FORBIDDEN = {
    "lst_day_c", "lst_night_c", "target",          # 目标 / 泄漏
    "grid_id", "date", "platform", "tile",          # 标识
    "lon", "lat", "lon_landcover", "lat_landcover", # 坐标（空间泄漏风险）
    "lon_dem", "lat_dem", "tile_dem",
    "qc_day", "qc_night",                           # 全空
}

# 特征分组（用于数据方案比较）
FEAT_STATIC = [
    "lc_tree_frac", "lc_shrub_frac", "lc_grass_frac", "lc_crop_frac",
    "lc_built_frac", "lc_bare_frac", "lc_water_frac", "lc_wetland_frac",
    "shannon", "largest_patch_frac", "n_classes",
]
FEAT_TERRAIN = [
    "elev_mean", "elev_std", "slope_mean", "aspect_sin", "aspect_cos",
    "relief_m", "elev_p10", "elev_p90",
]
FEAT_WEATHER = [
    "temperature_2m_max", "temperature_2m_min", "temperature_2m_mean",
    "wind_speed_10m_max", "wind_speed_10m_mean", "cloud_cover_mean",
    "precipitation_sum", "relative_humidity_2m_mean",
    "shortwave_radiation_sum",
]
FEAT_AIR = ["pm2_5_mean", "pm10_mean", "ozone_mean", "nitrogen_dioxide_mean"]

FEAT_ALL = FEAT_STATIC + FEAT_TERRAIN + FEAT_WEATHER + FEAT_AIR

# 时间外推划分：测试集日期严格晚于训练集
TRAIN_DATES = ["2024-11-07", "2024-11-14", "2024-11-21",
               "2024-11-27", "2024-12-04"]
TEST_DATES = ["2024-12-24", "2024-12-31"]


def load(dataset="ds_A"):
    """读取指南二产出的候选数据集。"""
    p = DATA2 / f"{dataset}.csv"
    if not p.exists():
        raise SystemExit(f"找不到 {p}，请先运行指南二的流水线")
    df = pd.read_csv(p)
    keep = [c for c in df.columns if c not in FORBIDDEN]
    df = df[keep + [TARGET, "date", "grid_id"]]
    df = df.dropna(subset=[TARGET])
    return df


def split(df, train_dates=None, test_dates=None):
    """按日期时间外推划分。"""
    tr_d = train_dates or TRAIN_DATES
    te_d = test_dates or TEST_DATES
    tr = df[df["date"].isin(tr_d)].copy()
    te = df[df["date"].isin(te_d)].copy()
    if len(tr) == 0 or len(te) == 0:
        # 日期对不上时退化为按排序后 80/20 切分，并打印警告
        dates = sorted(df["date"].unique())
        cut = max(1, int(len(dates) * 0.8))
        tr = df[df["date"].isin(dates[:cut])].copy()
        te = df[df["date"].isin(dates[cut:])].copy()
        print(f"  [警告] 指定日期不在数据中，退化为按日期排序 80/20 划分")
    return tr, te


def xy(df, features):
    """取特征矩阵与目标。缺失值用中位数填补（树模型不敏感，线性模型必要）。"""
    feats = [c for c in features if c in df.columns]
    X = df[feats].copy()
    for c in feats:
        if X[c].isna().any():
            X[c] = X[c].fillna(X[c].median())
    y = df[TARGET].to_numpy()
    return X, y, feats


def metrics(y_true, y_pred, groups=None):
    """回归评价指标。

    除常规 RMSE/MAE/R2/Bias 外，额外报告两个更贴合本任务的指标：

    R2_within: 按组（通常是观测日）去均值后的 R2。
        跨季节外推时整体 R2 会被"季节水平差"主导而变负，
        无法反映模型解释空间差异的能力。去均值后衡量的是
        "同一天内，模型能否区分哪个格点更热"——这正是热岛研究关心的。

    RMSE_within: 去均值后的 RMSE，同上。
    """
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    resid = y_true - y_pred
    mse = float(np.mean(resid ** 2))
    ss_res = float(np.sum(resid ** 2))
    ss_tot = float(np.sum((y_true - y_true.mean()) ** 2))
    out = {
        "RMSE": round(float(np.sqrt(mse)), 4),
        "MAE": round(float(np.mean(np.abs(resid))), 4),
        "R2": round(1 - ss_res / ss_tot if ss_tot > 0 else 0.0, 4),
        "Bias": round(float(np.mean(resid)), 4),
        "n": int(len(y_true)),
    }

    if groups is not None:
        g = pd.Series(np.asarray(groups)).reset_index(drop=True)
        yt = pd.Series(y_true)
        yp = pd.Series(y_pred)
        yt_dm = yt - yt.groupby(g).transform("mean")
        yp_dm = yp - yp.groupby(g).transform("mean")
        ss_res_w = float(np.sum((yt_dm - yp_dm) ** 2))
        ss_tot_w = float(np.sum((yt_dm - yt_dm.mean()) ** 2))
        out["R2_within"] = round(
            1 - ss_res_w / ss_tot_w if ss_tot_w > 0 else 0.0, 4)
        out["RMSE_within"] = round(
            float(np.sqrt(np.mean((yt_dm - yp_dm) ** 2))), 4)

    return out


def save_json(obj, name):
    p = DOCS / name
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str),
                 encoding="utf-8")
    return p


def summarize_importances(model, feats, topn=15):
    """统一取特征重要性。支持 Pipeline（取最后一个估计器）。"""
    target = model
    if hasattr(model, "named_steps"):
        target = list(model.named_steps.values())[-1]
    imp = None
    if hasattr(target, "feature_importances_"):
        imp = target.feature_importances_
    elif hasattr(target, "coef_"):
        imp = np.abs(np.ravel(target.coef_))
    if imp is None:
        return None
    if len(imp) != len(feats):
        return None
    s = pd.Series(imp, index=feats).sort_values(ascending=False)
    return s.head(topn)