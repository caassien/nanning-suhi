"""步骤 1-2：明确任务与指标，训练参照方法与至少五种机器学习模型。

参照方法（非机器学习）：
  1. 全局均值 —— 用训练集目标均值预测一切，检验模型是否学到东西
  2. 气候态基线 —— 用训练集同月份目标均值预测，真实业务参照

机器学习模型（默认参数）：
  3. 岭回归（线性基准）
  4. 随机森林
  5. 梯度提升（sklearn HistGradientBoosting）
  6. K 近邻
  7. 决策树
  8. （可选）XGBoost / LightGBM

输出: results/step2_model_comparison.csv, docs/step2_results.json
"""
from __future__ import annotations

import sys
import time
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.neighbors import KNeighborsRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeRegressor

from common_model import (
    FEAT_ALL, TARGET, load, metrics, save_json, split, xy,
)


class GlobalMean:
    """参照方法 1：全局均值。不是机器学习，作为下限。"""

    def fit(self, X, y):
        self.mean_ = float(np.mean(y))
        return self

    def predict(self, X):
        return np.full(len(X), self.mean_)


class Climatology:
    """参照方法 2：气候态。用同月份的历史均值预测。

    这是真实业务场景里"不看地表属性、只看季节"的参照，
    比全局均值更贴近实际可用的经验预报。
    """

    def fit(self, X, y, months):
        self.overall_ = float(np.mean(y))
        self.by_month_ = pd.Series(y).groupby(months.values).mean().to_dict()
        return self

    def predict(self, X, months):
        return np.array([self.by_month_.get(m, self.overall_)
                         for m in months.values])


def build_models():
    models = {}
    models["参照1-全局均值"] = ("baseline_mean", GlobalMean())
    models["参照2-气候态"] = ("baseline_clim", Climatology())

    models["岭回归"] = ("ml", Pipeline([
        ("scaler", StandardScaler()),
        ("model", Ridge(alpha=1.0)),
    ]))
    models["决策树"] = ("ml", DecisionTreeRegressor(random_state=42))
    models["随机森林"] = ("ml", RandomForestRegressor(
        n_estimators=100, random_state=42, n_jobs=-1))
    models["梯度提升"] = ("ml", HistGradientBoostingRegressor(random_state=42))
    models["K近邻"] = ("ml", Pipeline([
        ("scaler", StandardScaler()),
        ("model", KNeighborsRegressor(n_neighbors=5)),
    ]))

    # 可选：xgboost / lightgbm（缺 OpenMP 等原生依赖时跳过）
    try:
        from xgboost import XGBRegressor
        models["XGBoost"] = ("ml", XGBRegressor(
            n_estimators=100, random_state=42, n_jobs=-1,
            verbosity=0, tree_method="hist"))
    except Exception:  # noqa: BLE001
        pass
    try:
        from lightgbm import LGBMRegressor
        models["LightGBM"] = ("ml", LGBMRegressor(
            n_estimators=100, random_state=42, n_jobs=-1, verbose=-1))
    except Exception:  # noqa: BLE001
        pass

    return models


def main():
    print("=" * 76)
    print("步骤 1-2：建模任务、评价指标与初始模型比较")
    print("=" * 76)

    df = load("ds_A")
    print(f"\n数据: ds_A  {len(df)} 行")
    tr, te = split(df)
    print(f"训练集: {len(tr)} 行 ({tr['date'].nunique()} 天)  "
          f"{tr['date'].min()} ~ {tr['date'].max()}")
    print(f"测试集: {len(te)} 行 ({te['date'].nunique()} 天)  "
          f"{te['date'].min()} ~ {te['date'].max()}")

    Xtr, ytr, feats = xy(tr, FEAT_ALL)
    Xte, yte, _ = xy(te, FEAT_ALL)
    print(f"特征: {len(feats)} 个")
    print(f"目标: {TARGET}  训练均值 {ytr.mean():.2f} °C")

    tr_months = pd.to_datetime(tr["date"]).dt.month
    te_months = pd.to_datetime(te["date"]).dt.month

    rows = []
    preds = {"date": te["date"].to_numpy(),
             "grid_id": te["grid_id"].to_numpy(),
             "y_true": yte}
    models = build_models()
    print(f"\n共 {len(models)} 个方法（含 2 个参照）\n")

    for name, (kind, model) in models.items():
        t0 = time.time()
        try:
            if kind == "baseline_mean":
                model.fit(Xtr, ytr)
                p_va = model.predict(Xtr)
                p_te = model.predict(Xte)
            elif kind == "baseline_clim":
                model.fit(Xtr, ytr, tr_months)
                p_va = model.predict(Xtr, tr_months)
                p_te = model.predict(Xte, te_months)
            else:
                model.fit(Xtr, ytr)
                p_va = model.predict(Xtr)
                p_te = model.predict(Xte)
        except Exception as exc:  # noqa: BLE001
            print(f"  {name:14s} 失败: {type(exc).__name__} {exc}")
            continue

        m_tr = metrics(ytr, p_va, groups=tr["date"].to_numpy())
        m_te = metrics(yte, p_te, groups=te["date"].to_numpy())
        elapsed = time.time() - t0
        rows.append({
            "方法": name,
            "类型": "参照(非ML)" if kind != "ml" else "机器学习",
            "训练RMSE": m_tr["RMSE"],
            "训练RMSE_within": m_tr["RMSE_within"],
            "验证RMSE": m_te["RMSE"],
            "验证MAE": m_te["MAE"],
            "验证R2": m_te["R2"],
            "验证R2_within": m_te["R2_within"],
            "验证RMSE_within": m_te["RMSE_within"],
            "验证Bias": m_te["Bias"],
            "耗时s": round(elapsed, 2),
        })
        preds[name] = p_te
        print(f"  {name:14s} 验证 RMSE {m_te['RMSE']:6.3f}  "
              f"R2 {m_te['R2']:7.3f}  "
              f"R2_within {m_te['R2_within']:6.3f}  "
              f"({elapsed:.1f}s)")

    res = pd.DataFrame(rows).sort_values("验证RMSE")
    out = ROOT_RESULTS = Path(__file__).resolve().parent.parent / "results"
    out.mkdir(exist_ok=True)
    res.to_csv(out / "step2_model_comparison.csv", index=False)
    pd.DataFrame(preds).to_csv(out / "step2_predictions.csv", index=False)

    print("\n" + "=" * 76)
    print("按验证 RMSE 排序")
    print("=" * 76)
    print(res.to_string(index=False))

    save_json({
        "train_rows": len(tr), "test_rows": len(te),
        "train_dates": sorted(tr["date"].unique().tolist()),
        "test_dates": sorted(te["date"].unique().tolist()),
        "features": feats, "n_features": len(feats),
        "target": TARGET,
        "results": rows,
    }, "step2_results.json")

    print(f"\n结果写入 {out / 'step2_model_comparison.csv'}")


if __name__ == "__main__":
    main()