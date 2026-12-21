"""纯 numpy 的模型推理实现。

为什么不用 sklearn / scipy
--------------------------
本模型是「StandardScaler + Ridge 回归」，本质只是一个线性变换：

    y = ((x - mean) / scale) @ coef + intercept

用 numpy 几行就能算完，与 sklearn 结果**逐位一致**（已验证差值为 0）。
这样做的好处是打包时可以把 sklearn(22MB) 和 scipy(56MB) 整个排除，
安装包体积从 148 MB 降到 40 MB 量级。

参数在 resources/model_params.json 中，由 03-建模实验/models/final_model.joblib
导出而来。
"""
from __future__ import annotations

import json
import math
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
PARAM_CANDIDATES = [
    APP_DIR / "resources" / "model_params.json",
    APP_DIR.parent / "resources" / "model_params.json",
]


class ModelError(Exception):
    """模型加载或预测失败。"""


def find_params():
    for p in PARAM_CANDIDATES:
        if p.exists():
            return p
    return None


def load_params():
    p = find_params()
    if p is None:
        raise ModelError(
            "找不到模型参数文件 model_params.json。\n"
            "请确认安装目录下存在 resources/model_params.json。\n"
            f"已尝试路径：\n" + "\n".join(f"  - {x}" for x in PARAM_CANDIDATES)
        )
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise ModelError(f"模型参数文件损坏，无法读取：{exc}") from exc

    for key in ("features", "mean", "scale", "coef", "intercept"):
        if key not in d:
            raise ModelError(f"模型参数缺少必要字段：{key}")
    if not (len(d["features"]) == len(d["mean"]) == len(d["scale"])
            == len(d["coef"])):
        raise ModelError(
            "模型参数维度不一致：features/mean/scale/coef 长度应相同，"
            f"实际为 {len(d['features'])}/{len(d['mean'])}/"
            f"{len(d['scale'])}/{len(d['coef'])}")
    d["_path"] = str(p)
    return d


def predict_raw(params: dict, values: list[float]) -> float:
    """核心推理：标准化后做线性组合。

    values 必须与 params["features"] 等长、同序。
    """
    total = params["intercept"]
    for v, mu, sd, w in zip(values, params["mean"], params["scale"],
                            params["coef"]):
        # scale_ 理论上不为 0；为 0 说明该特征训练时是常数，贡献恒为 0
        if sd == 0:
            continue
        total += ((v - mu) / sd) * w
    return total


def predict_batch_raw(params: dict, rows: list[list[float]]) -> list[float]:
    return [predict_raw(params, r) for r in rows]


def feature_contributions(params: dict, values: list[float],
                          topn: int = 10):
    """逐特征贡献 = ((x - mean)/scale) * coef，按绝对值排序取前 topn。

    返回 [(特征名, 贡献值), ...]，已按绝对值降序。
    """
    items = []
    for f, v, mu, sd, w in zip(params["features"], values, params["mean"],
                               params["scale"], params["coef"]):
        if sd == 0:
            contrib = 0.0
        else:
            contrib = ((v - mu) / sd) * w
        items.append((f, contrib))
    items.sort(key=lambda kv: abs(kv[1]), reverse=True)
    return items[:topn]


def is_missing(v) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    try:
        return math.isnan(float(v)) if isinstance(v, (int, float)) else False
    except (TypeError, ValueError):
        return False