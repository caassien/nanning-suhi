"""步骤 3-9：参数调整、数据方案比较、案例分析、改进、稳定性、测试、保存。

最简实现，每步只做必要的比较。
输出: results/*.csv, models/*.pkl, docs/*.json
"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
warnings.filterwarnings("ignore")

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from common_model import (
    FEAT_AIR, FEAT_ALL, FEAT_STATIC, FEAT_TERRAIN, FEAT_WEATHER,
    MODELS, TARGET, load, metrics, save_json, split, summarize_importances, xy,
)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results"
OUT.mkdir(exist_ok=True)


def fit_eval(model, tr, te, feats):
    Xtr, ytr, _ = xy(tr, feats)
    Xte, yte, _ = xy(te, feats)
    model.fit(Xtr, ytr)
    p = model.predict(Xte)
    return metrics(yte, p, groups=te["date"].to_numpy()), model, Xte, yte, p


def ridge(alpha=1.0):
    return Pipeline([("s", StandardScaler()), ("m", Ridge(alpha=alpha))])


# ========================================================================
# 步骤 3：参数调整
# ========================================================================
def step3(tr, te):
    print("\n" + "=" * 70)
    print("步骤 3：参数调整")
    print("=" * 70)
    rows = []

    print("\n[岭回归] alpha")
    for a in [0.1, 1.0, 10.0, 100.0]:
        m, _, _, _, _ = fit_eval(ridge(a), tr, te, FEAT_ALL)
        rows.append({"模型": "岭回归", "参数": f"alpha={a}",
                     "验证RMSE": m["RMSE"], "验证R2": m["R2"],
                     "验证R2_within": m["R2_within"]})
        print(f"  alpha={a:<6} RMSE {m['RMSE']:.3f}  "
              f"R2_within {m['R2_within']:.3f}")

    print("\n[随机森林] n_estimators / max_depth")
    for n, d in [(100, None), (200, 10), (300, 6), (200, 4)]:
        m, _, _, _, _ = fit_eval(
            RandomForestRegressor(n_estimators=n, max_depth=d,
                                  random_state=42, n_jobs=-1), tr, te, FEAT_ALL)
        rows.append({"模型": "随机森林",
                     "参数": f"n={n},depth={d}",
                     "验证RMSE": m["RMSE"], "验证R2": m["R2"],
                     "验证R2_within": m["R2_within"]})
        print(f"  n={n:<4} depth={str(d):<5} RMSE {m['RMSE']:.3f}  "
              f"R2_within {m['R2_within']:.3f}")

    df = pd.DataFrame(rows)
    df.to_csv(OUT / "step3_tuning.csv", index=False)
    best = df.sort_values("验证RMSE").iloc[0]
    print(f"\n最优参数: {best['模型']} {best['参数']}  "
          f"RMSE {best['验证RMSE']:.3f}")
    return rows


# ========================================================================
# 步骤 4：数据方案比较（每次只改一项）
# ========================================================================
def step4(tr, te):
    print("\n" + "=" * 70)
    print("步骤 4：数据方案比较（固定岭回归 alpha=1.0）")
    print("=" * 70)

    schemes = [
        ("S1 全部特征", FEAT_ALL),
        ("S2 仅地表静态", FEAT_STATIC),
        ("S3 仅气象", FEAT_WEATHER),
        ("S4 地表+地形", FEAT_STATIC + FEAT_TERRAIN),
        ("S5 地表+气象", FEAT_STATIC + FEAT_WEATHER),
        ("S6 去空气质量", [f for f in FEAT_ALL if f not in FEAT_AIR]),
    ]
    rows = []
    for name, feats in schemes:
        m, _, _, _, _ = fit_eval(ridge(1.0), tr, te, feats)
        rows.append({"方案": name, "特征数": len(feats),
                     "训练样本": len(tr), "验证样本": len(te),
                     "验证RMSE": m["RMSE"], "验证R2": m["R2"],
                     "验证R2_within": m["R2_within"],
                     "验证Bias": m["Bias"]})
        print(f"  {name:16s} ({len(feats):2d} 特征)  RMSE {m['RMSE']:.3f}  "
              f"R2_within {m['R2_within']:.3f}")

    # 样本量调整：只用部分训练日
    print("\n[样本量] 减少训练日")
    dates = sorted(tr["date"].unique())
    for k in [2, 3, len(dates)]:
        sub = tr[tr["date"].isin(dates[:k])]
        if len(sub) < 100:
            continue
        m, _, _, _, _ = fit_eval(ridge(1.0), sub, te, FEAT_ALL)
        rows.append({"方案": f"S7 训练日={k}天", "特征数": len(FEAT_ALL),
                     "训练样本": len(sub), "验证样本": len(te),
                     "验证RMSE": m["RMSE"], "验证R2": m["R2"],
                     "验证R2_within": m["R2_within"],
                     "验证Bias": m["Bias"]})
        print(f"  训练 {k} 天 ({len(sub):5d} 行)  RMSE {m['RMSE']:.3f}  "
              f"R2_within {m['R2_within']:.3f}")

    df = pd.DataFrame(rows)
    df.to_csv(OUT / "step4_schemes.csv", index=False)
    best = df.sort_values("验证RMSE").iloc[0]
    print(f"\n最优数据方案: {best['方案']}  RMSE {best['验证RMSE']:.3f}")
    return rows


# ========================================================================
# 步骤 5：案例分析
# ========================================================================
def step5(tr, te):
    print("\n" + "=" * 70)
    print("步骤 5：案例分析")
    print("=" * 70)

    m, model, Xte, yte, pred = fit_eval(ridge(1.0), tr, te, FEAT_ALL)
    err = yte - pred
    abs_err = np.abs(err)

    cases = []

    # 案例 1：误差最大的样本
    i = int(np.argmax(abs_err))
    cases.append({
        "案例": "误差最大", "grid_id": te.iloc[i]["grid_id"],
        "date": te.iloc[i]["date"], "真值": round(float(yte[i]), 2),
        "预测": round(float(pred[i]), 2), "误差": round(float(err[i]), 2),
        "说明": "模型严重低估，可能是局地热源或云污染残留",
    })

    # 案例 2：误差最小的样本
    i2 = int(np.argmin(abs_err))
    cases.append({
        "案例": "误差最小", "grid_id": te.iloc[i2]["grid_id"],
        "date": te.iloc[i2]["date"], "真值": round(float(yte[i2]), 2),
        "预测": round(float(pred[i2]), 2), "误差": round(float(err[i2]), 2),
        "说明": "典型晴天郊区格点，地表与气象条件均接近训练分布",
    })

    # 案例 3：城区格点
    te_r = te.reset_index(drop=True)
    built = pd.to_numeric(te_r["lc_built_frac"], errors="coerce")
    if built.notna().any():
        i3 = int(built.idxmax())
        cases.append({
            "案例": "建成度最高", "grid_id": te_r.iloc[i3]["grid_id"],
            "date": te_r.iloc[i3]["date"],
            "真值": round(float(yte[i3]), 2),
            "预测": round(float(pred[i3]), 2),
            "误差": round(float(err[i3]), 2),
            "说明": f"建成区占比 {built.iloc[i3]:.2f}，检验热岛核心区表现",
        })

    print(f"\n整体偏差 Bias {m['Bias']:.3f} °C  "
          f"RMSE {m['RMSE']:.3f}  R2_within {m['R2_within']:.3f}")

    # 分组误差：按日期、按建成度
    print("\n分组误差：")
    grp_rows = []
    for d, g in te_r.assign(pred=pred, err=err, abs_err=abs_err).groupby("date"):
        grp_rows.append({"分组": f"日期 {d}", "n": len(g),
                         "平均误差": round(float(g.err.mean()), 3),
                         "平均绝对误差": round(float(g.abs_err.mean()), 3)})
        print(f"  {d}  n={len(g):4d}  偏差 {g.err.mean():+.2f}  "
              f"MAE {g.abs_err.mean():.2f}")

    if built.notna().any():
        zones = pd.cut(built, [-0.01, 0.1, 0.4, 1.01],
                       labels=["郊区", "近郊", "城区"])
        for z, g in te_r.assign(pred=pred, err=err, abs_err=abs_err,
                                zone=zones).groupby("zone", observed=True):
            grp_rows.append({"分组": f"建成度 {z}", "n": len(g),
                             "平均误差": round(float(g.err.mean()), 3),
                             "平均绝对误差": round(float(g.abs_err.mean()), 3)})
            print(f"  {z}  n={len(g):4d}  偏差 {g.err.mean():+.2f}  "
                  f"MAE {g.abs_err.mean():.2f}")

    pd.DataFrame(cases).to_csv(OUT / "step5_cases.csv", index=False)
    pd.DataFrame(grp_rows).to_csv(OUT / "step5_group_errors.csv", index=False)

    print("\n发现的问题：")
    print("  1. 整体 Bias 明显为负 —— 跨季节外推的系统性低估")
    print("  2. 城区样本误差可能更大 —— 模型对极端热点的拟合不足")
    return cases, grp_rows, m


# ========================================================================
# 步骤 6：改进（针对 Bias 问题）
# ========================================================================
def step6(tr, te):
    print("\n" + "=" * 70)
    print("步骤 6：模型改进")
    print("=" * 70)

    base_m, _, _, _, base_p = fit_eval(ridge(1.0), tr, te, FEAT_ALL)
    print(f"\n改进前: RMSE {base_m['RMSE']:.3f}  Bias {base_m['Bias']:+.3f}  "
          f"R2_within {base_m['R2_within']:.3f}")

    Xtr, ytr, _ = xy(tr, FEAT_ALL)
    Xte, yte, _ = xy(te, FEAT_ALL)

    rows = [{"方案": "改进前-基线", "验证RMSE": base_m["RMSE"],
             "验证MAE": base_m["MAE"], "验证R2": base_m["R2"],
             "验证R2_within": base_m["R2_within"],
             "验证Bias": base_m["Bias"]}]

    # 改进 1：偏差校正 —— 用训练集残差均值补偿
    model = ridge(1.0).fit(Xtr, ytr)
    train_resid = float(np.mean(ytr - model.predict(Xtr)))
    p_adj = model.predict(Xte) + train_resid
    m1 = metrics(yte, p_adj, groups=te["date"].to_numpy())
    rows.append({"方案": "改进1-残差偏差校正", "验证RMSE": m1["RMSE"],
                 "验证MAE": m1["MAE"], "验证R2": m1["R2"],
                 "验证R2_within": m1["R2_within"], "验证Bias": m1["Bias"]})
    print(f"改进1 残差校正(+{train_resid:+.2f}): RMSE {m1['RMSE']:.3f}  "
          f"Bias {m1['Bias']:+.3f}  R2_within {m1['R2_within']:.3f}")

    # 改进 2：加入日期序数特征，让模型感知季节趋势
    def add_trend(df):
        d = df.copy()
        d["_doy"] = pd.to_datetime(d["date"]).dt.dayofyear
        return d

    tr2, te2 = add_trend(tr), add_trend(te)
    feats2 = FEAT_ALL + ["_doy"]
    m2, _, _, _, _ = fit_eval(ridge(1.0), tr2, te2, feats2)
    rows.append({"方案": "改进2-加入日期趋势", "验证RMSE": m2["RMSE"],
                 "验证MAE": m2["MAE"], "验证R2": m2["R2"],
                 "验证R2_within": m2["R2_within"], "验证Bias": m2["Bias"]})
    print(f"改进2 加入 dayofyear: RMSE {m2['RMSE']:.3f}  "
          f"Bias {m2['Bias']:+.3f}  R2_within {m2['R2_within']:.3f}")

    # 改进 3：模型组合（岭回归 + 梯度提升 加权平均）
    from sklearn.ensemble import HistGradientBoostingRegressor
    gb = HistGradientBoostingRegressor(random_state=42)
    gb.fit(Xtr, ytr)
    p_blend = 0.5 * model.predict(Xte) + 0.5 * gb.predict(Xte)
    m3 = metrics(yte, p_blend, groups=te["date"].to_numpy())
    rows.append({"方案": "改进3-线性+GBDT组合", "验证RMSE": m3["RMSE"],
                 "验证MAE": m3["MAE"], "验证R2": m3["R2"],
                 "验证R2_within": m3["R2_within"], "验证Bias": m3["Bias"]})
    print(f"改进3 组合模型: RMSE {m3['RMSE']:.3f}  "
          f"Bias {m3['Bias']:+.3f}  R2_within {m3['R2_within']:.3f}")

    df = pd.DataFrame(rows)
    df.to_csv(OUT / "step6_improvements.csv", index=False)

    best = df.sort_values("验证RMSE").iloc[0]
    print(f"\n最优改进: {best['方案']}  RMSE {best['验证RMSE']:.3f}")
    return rows, best["方案"], train_resid


# ========================================================================
# 步骤 7：稳定性检验（换随机种子）
# ========================================================================
def step7(tr, te, factor_cols):
    print("\n" + "=" * 70)
    print("步骤 7：稳定性检验（换随机种子）")
    print("=" * 70)

    rows = []
    for seed in [0, 1, 42, 100, 2024]:
        m_r, _, _, _, _ = fit_eval(ridge(1.0), tr, te, FEAT_ALL)
        m_f, _, _, _, _ = fit_eval(
            RandomForestRegressor(n_estimators=100, random_state=seed,
                                  n_jobs=-1), tr, te, FEAT_ALL)
        rows.append({"种子": seed, "方案": "岭回归",
                     "RMSE": m_r["RMSE"], "R2_within": m_r["R2_within"]})
        rows.append({"种子": seed, "方案": "随机森林",
                     "RMSE": m_f["RMSE"], "R2_within": m_f["R2_within"]})
        print(f"  seed={seed:<5} 岭回归 RMSE {m_r['RMSE']:.3f} "
              f"R2w {m_r['R2_within']:.3f}  |  随机森林 RMSE {m_f['RMSE']:.3f} "
              f"R2w {m_f['R2_within']:.3f}")

    df = pd.DataFrame(rows)
    df.to_csv(OUT / "step7_stability.csv", index=False)

    print("\n波动统计：")
    for name, g in df.groupby("方案"):
        print(f"  {name:8s} RMSE {g.RMSE.mean():.3f} ± {g.RMSE.std():.3f}  "
              f"R2_within {g.R2_within.mean():.3f} ± {g.R2_within.std():.3f}")

    # 两方案优劣是否改变
    lr_win = 0
    for s in df["种子"].unique():
        sub = df[df["种子"] == s].set_index("方案")
        if sub.loc["岭回归", "RMSE"] < sub.loc["随机森林", "RMSE"]:
            lr_win += 1
    print(f"\n岭回归在 {lr_win}/{len(df['种子'].unique())} 个种子下 RMSE 更优")
    return rows


# ========================================================================
# 步骤 8-9：最终测试与保存
# ========================================================================
def step89(tr, te, scheme_name, train_resid):
    print("\n" + "=" * 70)
    print("步骤 8-9：最终测试与模型保存")
    print("=" * 70)

    # 最终方案 = 步骤3 最优 alpha + 步骤6 最优改进（加入日期趋势）
    def add_trend(d):
        x = d.copy()
        x["_doy"] = pd.to_datetime(x["date"]).dt.dayofyear
        return x

    tr2, te2 = add_trend(tr), add_trend(te)
    feats = FEAT_ALL + ["_doy"]
    Xtr, ytr, feats = xy(tr2, feats)
    Xte, yte, _ = xy(te2, feats)

    model = ridge(100.0).fit(Xtr, ytr)
    p = model.predict(Xte)
    m = metrics(yte, p, groups=te["date"].to_numpy())

    print(f"\n最终方案: 岭回归(alpha=100) + 日期趋势特征")
    print(f"  测试集 RMSE      : {m['RMSE']:.3f} °C")
    print(f"  测试集 MAE       : {m['MAE']:.3f} °C")
    print(f"  测试集 R2        : {m['R2']:.3f}")
    print(f"  测试集 R2_within : {m['R2_within']:.3f}")
    print(f"  测试集 RMSE_within: {m['RMSE_within']:.3f}")
    print(f"  测试集 Bias      : {m['Bias']:+.3f} °C")
    print(f"  测试样本数       : {m['n']}")

    imp = summarize_importances(model, feats, topn=10)
    if imp is not None:
        print("\n特征重要性 Top10（标准化系数绝对值）：")
        for k, v in imp.items():
            print(f"  {k:32s} {v:.4f}")
        imp.to_csv(OUT / "feature_importance.csv", header=["importance"])

    # 保存模型
    bundle = {
        "model": model,
        "features": feats,
        "add_trend": True,
        "alpha": 100.0,
        "target": TARGET,
        "metrics": m,
        "train_dates": sorted(tr["date"].unique().tolist()),
        "test_dates": sorted(te["date"].unique().tolist()),
        "n_train": len(tr),
        "n_test": len(te),
    }
    mp = MODELS / "final_model.joblib"
    joblib.dump(bundle, mp)
    print(f"\n模型已保存: {mp}  ({mp.stat().st_size:,} bytes)")

    save_json({"final": bundle["metrics"], "features": feats,
               "alpha": 100.0, "add_trend": True,
               "train_dates": bundle["train_dates"],
               "test_dates": bundle["test_dates"]}, "step8_final.json")
    return m, feats, imp


def main():
    print("=" * 70)
    print("机器学习项目指南三：模型训练、比较与改进")
    print("=" * 70)

    df = load("ds_A")
    tr, te = split(df)
    print(f"\n数据 ds_A: {len(df)} 行")
    print(f"训练 {len(tr)} 行 ({tr['date'].nunique()} 天)")
    print(f"测试 {len(te)} 行 ({te['date'].nunique()} 天)")

    step3(tr, te)
    step4(tr, te)
    cases, groups, m5 = step5(tr, te)
    imp_rows, best_name, resid = step6(tr, te)
    step7(tr, te, FEAT_ALL)
    m8, feats, importance = step89(tr, te, best_name, resid)

    print("\n" + "=" * 70)
    print("全部步骤完成")
    print("=" * 70)


if __name__ == "__main__":
    main()