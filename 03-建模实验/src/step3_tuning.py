"""步骤 3：对初始表现最好且有改进空间的模型做参数调整。

依据步骤 2 的结果选择模型：
  - 岭回归初始最好（RMSE 1.95, R2_within 0.62），但 alpha 未调优
  - 梯度提升初始 R2_within 0.53，正则化与学习率有较大调整空间

保持数据划分、特征、指标完全一致，只改模型参数。

输出: results/step3_tuning.csv, docs/step3_results.json
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
warnings.filterwarnings("ignore")

import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from common_model import FEAT_ALL, load, metrics, save_json, split, xy

OUT = Path(__file__).resolve().parent.parent / "results"


def eval_model(model, tr, te, feats):
    Xtr, ytr, _ = xy(tr, feats)
    Xte, yte, _ = xy(te, feats)
    model.fit(Xtr, ytr)
    p = model.predict(Xte)
    return metrics(yte, p, groups=te["date"].to_numpy())


def main():
    print("=" * 76)
    print("步骤 3：参数调整")
    print("=" * 76)

    df = load("ds_A")
    tr, te = split(df)
    print(f"训练 {len(tr)} 行 / 测试 {len(te)} 行，特征 {len(FEAT_ALL)} 个")

    rows = []

    # ---------- 岭回归：alpha ----------
    print("\n[岭回归] alpha 网格")
    for alpha in [0.01, 0.1, 1.0, 10.0, 100.0, 1000.0]:
        m = Pipeline([("s", StandardScaler()), ("m", Ridge(alpha=alpha))])
        r = eval_model(m, tr, te, FEAT_ALL)
        rows.append({"模型": "岭回归", "参数": f"alpha={alpha}",
                     "验证RMSE": r["RMSE"], "验证R2": r["R2"],
                     "验证R2_within": r["R2_within"],
                     "验证RMSE_within": r["RMSE_within"],
                     "验证Bias": r["Bias"]})
        print(f"  alpha={alpha:<8} RMSE {r['RMSE']:6.3f}  "
              f"R2 {r['R2']:7.3f}  R2_within {r['R2_within']:6.3f}")

    # ---------- 梯度提升：learning_rate x max_depth x l2 ----------
    print("\n[梯度提升] 学习率 / 树深 / 正则 网格")
    grid = [
        {"learning_rate": 0.1, "max_depth": None, "l2_regularization": 0.0},
        {"learning_rate": 0.1, "max_depth": 3, "l2_regularization": 0.0},
        {"learning_rate": 0.05, "max_depth": 3, "l2_regularization": 1.0},
        {"learning_rate": 0.05, "max_depth": 5, "l2_regularization": 1.0},
        {"learning_rate": 0.03, "max_depth": 4, "l2_regularization": 10.0},
        {"learning_rate": 0.02, "max_depth": 3, "l2_regularization": 10.0},
        {"learning_rate": 0.01, "max_depth": 3, "l2_regularization": 5.0},
    ]
    for g in grid:
        m = HistGradientBoostingRegressor(
            random_state=42, max_iter=200, **g)
        r = eval_model(m, tr, te, FEAT_ALL)
        label = (f"lr={g['learning_rate']},depth={g['max_depth']},"
                 f"l2={g['l2_regularization']}")
        rows.append({"模型": "梯度提升", "参数": label,
                     "验证RMSE": r["RMSE"], "验证R2": r["R2"],
                     "验证R2_within": r["R2_within"],
                     "验证RMSE_within": r["RMSE_within"],
                     "验证Bias": r["Bias"]})
        print(f"  {label:38s} RMSE {r['RMSE']:6.3f}  "
              f"R2_within {r['R2_within']:6.3f}")

    res = pd.DataFrame(rows)
    res.to_csv(OUT / "step3_tuning.csv", index=False)

    print("\n" + "=" * 76)
    print("参数调整汇总（按验证 RMSE 排序）")
    print("=" * 76)
    print(res.sort_values("验证RMSE").to_string(index=False))

    save_json({"grid": rows}, "step3_results.json")
    print(f"\n写入 {OUT / 'step3_tuning.csv'}")


if __name__ == "__main__":
    main()