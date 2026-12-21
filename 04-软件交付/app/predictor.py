"""核心预测逻辑：与 GUI 解耦，便于单独测试。

模型来自指南三的岭回归（alpha=100）+ 日期趋势特征。
"""
from __future__ import annotations

import json
import math
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

APP_DIR = Path(__file__).resolve().parent
# 优先用随程序打包的模型；其次回退到开发目录（03-建模实验）里的原始模型
BUNDLE_CANDIDATES = [
    APP_DIR / "resources" / "final_model.joblib",
    APP_DIR.parent / "models" / "final_model.joblib",
    APP_DIR.parent.parent / "03-建模实验" / "models" / "final_model.joblib",
]

# 地类编码（ESA WorldCover）
LANDCOVER_CLASSES = [
    "林地", "灌木", "草地", "耕地", "建成区", "裸地", "水体", "湿地",
]

# 特征的中文名，用于界面展示
FEATURE_LABELS = {
    "lc_tree_frac": "林地占比",
    "lc_shrub_frac": "灌木占比",
    "lc_grass_frac": "草地占比",
    "lc_crop_frac": "耕地占比",
    "lc_built_frac": "建成区占比",
    "lc_bare_frac": "裸地占比",
    "lc_water_frac": "水体占比",
    "lc_wetland_frac": "湿地占比",
    "shannon": "景观多样性指数",
    "largest_patch_frac": "最大斑块占比",
    "n_classes": "地类数量",
    "elev_mean": "平均高程(m)",
    "elev_std": "高程标准差",
    "slope_mean": "平均坡度(°)",
    "aspect_sin": "坡向正弦",
    "aspect_cos": "坡向余弦",
    "relief_m": "地形起伏(m)",
    "elev_p10": "高程10分位",
    "elev_p90": "高程90分位",
    "temperature_2m_max": "日最高气温(°C)",
    "temperature_2m_min": "日最低气温(°C)",
    "temperature_2m_mean": "日均气温(°C)",
    "wind_speed_10m_max": "最大风速(m/s)",
    "wind_speed_10m_mean": "平均风速(m/s)",
    "cloud_cover_mean": "平均云量(%)",
    "precipitation_sum": "日降水(mm)",
    "relative_humidity_2m_mean": "相对湿度(%)",
    "shortwave_radiation_sum": "短波辐射",
    "pm2_5_mean": "PM2.5(μg/m³)",
    "pm10_mean": "PM10(μg/m³)",
    "ozone_mean": "臭氧(μg/m³)",
    "nitrogen_dioxide_mean": "二氧化氮(μg/m³)",
    "_doy": "年积日",
}

# 热风险分级：基于预测 LST 的绝对阈值
# 阈值参考南宁旱季实际地表温度分布（ds_A 训练集分位数：
# 10% 分位 21.4°C，中位数 24.3°C，90% 分位 27.5°C），
# 并按对人体热危害的常识做等距划分。
RISK_LEVELS = [
    (20.0, "低", "#2e7d32", "地表温度较低，热风险小"),
    (23.0, "中", "#f9a825", "地表温度中等，注意午后户外活动"),
    (26.0, "高", "#ef6c00", "地表温度偏高，减少长时间户外暴露"),
    (99.0, "极高", "#c62828", "地表温度很高，存在明显热风险"),
]

# 训练集目标值的合理区间（ds_A：min 12.25, max 34.35 °C）。
# 线性模型在多特征同时偏离训练分布时会外推出荒谬结果
# （实测出现过 49.92 °C），必须做输出裁剪。
TRAIN_TARGET_MIN = 12.25
TRAIN_TARGET_MAX = 34.35

# 关键输入的训练取值范围，超出时警告用户
INPUT_RANGES = {
    "temperature_2m_max": (16.0, 33.1),
    "temperature_2m_min": (2.0, 26.0),
    "temperature_2m_mean": (11.0, 26.9),
    "lc_built_frac": (0.0, 0.95),
    "lc_tree_frac": (0.0, 1.0),
    "elev_mean": (65.8, 403.4),
}


def check_input_range(record: dict) -> list[str]:
    """检查输入是否超出训练数据范围，返回警告列表。"""
    warns = []
    for k, (lo, hi) in INPUT_RANGES.items():
        v = record.get(k)
        if v is None:
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if v < lo or v > hi:
            label = FEATURE_LABELS.get(k, k)
            warns.append(f"{label} = {v:g} 超出训练范围 [{lo:g}, {hi:g}]，"
                         f"预测可能不可靠")
    return warns


def clip_prediction(value: float) -> tuple[float, bool]:
    """把预测值裁剪到训练目标范围内。返回 (裁剪后值, 是否发生裁剪)。"""
    if value < TRAIN_TARGET_MIN:
        return TRAIN_TARGET_MIN, True
    if value > TRAIN_TARGET_MAX:
        return TRAIN_TARGET_MAX, True
    return value, False


class ModelError(Exception):
    """模型加载或预测失败。"""


def find_bundle():
    for p in BUNDLE_CANDIDATES:
        if p.exists():
            return p
    return None


def load_model():
    p = find_bundle()
    if p is None:
        raise ModelError(
            "找不到模型文件 final_model.joblib。\n"
            "请确认安装目录下存在 resources/final_model.joblib。\n"
            f"已尝试路径：\n" + "\n".join(f"  - {x}" for x in BUNDLE_CANDIDATES)
        )
    try:
        bundle = joblib.load(p)
    except Exception as exc:  # noqa: BLE001
        raise ModelError(f"模型文件损坏，无法读取：{exc}") from exc
    for key in ("model", "features"):
        if key not in bundle:
            raise ModelError(f"模型文件缺少必要字段：{key}")
    bundle["_path"] = str(p)
    return bundle


def risk_level(lst_c):
    for threshold, name, color, desc in RISK_LEVELS:
        if lst_c < threshold:
            return name, color, desc
    return RISK_LEVELS[-1][1], RISK_LEVELS[-1][2], RISK_LEVELS[-1][3]


def prep_row(record: dict, features: list, median: dict | None = None) -> pd.DataFrame:
    """把一条记录整理成模型输入。

    自动补年积日。缺失字段用**模型训练时的中位数**填补（不是 0），
    并返回缺失字段列表供界面提示。

    为什么必须用训练中位数：模型是在完整特征上训练的，
    用 0 填补会让植被比例、气温等特征偏离真实分布，
    实测会导致预测偏低 4-5 °C。
    """
    row = dict(record)
    date = row.get("date")
    if "_doy" in features and "_doy" not in row:
        try:
            row["_doy"] = datetime.strptime(
                str(date), "%Y-%m-%d").timetuple().tm_yday
        except (ValueError, TypeError):
            row["_doy"] = 330  # 缺失时用 11 月末典型值

    def is_missing(v):
        if v is None:
            return True
        if isinstance(v, float) and math.isnan(v):
            return True
        try:
            return bool(pd.isna(v))
        except (TypeError, ValueError):
            return False

    missing = [f for f in features if is_missing(row.get(f))]
    filled = {}
    for f in features:
        v = row.get(f)
        if is_missing(v):
            if median and f in median and not pd.isna(median[f]):
                v = median[f]
            else:
                v = 0.0
        filled[f] = float(v)
    X = pd.DataFrame([filled], columns=features)
    return X, missing


def predict_one(bundle, record: dict) -> dict:
    feats = bundle["features"]
    X, missing = prep_row(record, feats, bundle.get("impute_median"))
    try:
        raw = float(bundle["model"].predict(X)[0])
    except Exception as exc:  # noqa: BLE001
        raise ModelError(f"模型预测失败：{exc}") from exc

    lst, clipped = clip_prediction(raw)
    level, color, desc = risk_level(lst)
    warnings = check_input_range(record)
    if clipped:
        warnings.insert(0,
                        f"模型原始输出 {raw:.1f} °C 超出训练数据范围，"
                        f"已裁剪到 {lst:.1f} °C。请检查输入是否偏离训练分布。")
    return {
        "lst_pred": round(lst, 2),
        "raw_pred": round(raw, 2),
        "clipped": clipped,
        "risk_level": level,
        "risk_color": color,
        "risk_desc": desc,
        "missing_features": missing,
        "warnings": warnings,
        "n_features": len(feats),
    }


def predict_batch(bundle, df: pd.DataFrame) -> pd.DataFrame:
    """批量预测。返回原表 + 预测列 + 风险等级。"""
    feats = bundle["features"]
    med = bundle.get("impute_median")
    out = df.copy()
    rows = []
    for _, r in out.iterrows():
        rec = {f: (None if pd.isna(r.get(f)) else r.get(f)) for f in feats}
        rows.append(prep_row(rec, feats, med)[0])
    X = pd.concat(rows, ignore_index=True)
    raw = bundle["model"].predict(X)
    clipped = np.array([clip_prediction(float(v))[0] for v in raw])
    out["预测LST_C"] = np.round(clipped, 2)
    out["热风险"] = [risk_level(v)[0] for v in clipped]
    out["原始输出"] = np.round(raw, 2)
    out["已裁剪"] = [bool(clip_prediction(float(v))[1]) for v in raw]
    return out


def feature_contributions(bundle, record: dict):
    """线性模型的可解释性：系数 × 特征值 = 该特征的贡献。

    这是扩展功能之一，让用户看到"为什么预测出这个温度"。
    """
    feats = bundle["features"]
    model = bundle["model"]
    X, _ = prep_row(record, feats, bundle.get("impute_median"))
    est = model
    if hasattr(model, "named_steps"):
        est = list(model.named_steps.values())[-1]
        # 用 pipeline 的 scaler 变换后再乘系数
        scaler = model.named_steps.get("s")
        Xs = scaler.transform(X) if scaler is not None else X
    else:
        Xs = X
    coef = np.ravel(est.coef_)
    vals = np.ravel(Xs)
    contrib = coef * vals
    s = pd.Series(contrib, index=feats).sort_values(key=abs, ascending=False)
    return s.head(10), float(np.ravel(est.intercept_)[0])


# ----------------------------------------------------------------------
# Open-Meteo 实时数据
# ----------------------------------------------------------------------
def fetch_weather(lat: float, lon: float, date: str):
    """从 Open-Meteo 拉取指定日期的气象数据。"""
    try:
        d = datetime.strptime(date, "%Y-%m-%d").date()
    except (ValueError, TypeError) as exc:
        raise ModelError(
            f"日期格式无效：{date}\n应为 YYYY-MM-DD，例如 2024-12-24") from exc
    today = datetime.now().date()
    if d > today:
        raise ModelError(
            f"不能获取未来日期（{date}）的气象数据。\n"
            f"请选择 {today} 或更早的日期。")

    vars_ = ("temperature_2m_max,temperature_2m_min,temperature_2m_mean,"
             "wind_speed_10m_max,wind_speed_10m_mean,cloud_cover_mean,"
             "precipitation_sum,relative_humidity_2m_mean,"
             "shortwave_radiation_sum")
    url = ("https://archive-api.open-meteo.com/v1/archive"
           f"?latitude={lat}&longitude={lon}"
           f"&start_date={date}&end_date={date}"
           f"&daily={vars_}&timezone=Asia%2FShanghai")
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "nanning-suhi-app/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as exc:
        raise ModelError(f"气象服务返回错误 HTTP {exc.code}") from exc
    except Exception as exc:  # noqa: BLE001
        raise ModelError(
            f"无法连接气象服务，请检查网络。\n{type(exc).__name__}: {exc}"
        ) from exc

    daily = data.get("daily") or {}
    if not daily.get("time"):
        raise ModelError("气象服务未返回该日期的数据")

    out = {"date": date, "elevation_m": data.get("elevation")}
    for k, v in daily.items():
        if k == "time":
            continue
        out[k] = v[0] if v else None
    return out


def fetch_air_quality(lat: float, lon: float, date: str):
    """从 Open-Meteo 拉取空气质量，换算成日均值。"""
    url = ("https://air-quality-api.open-meteo.com/v1/air-quality"
           f"?latitude={lat}&longitude={lon}"
           f"&start_date={date}&end_date={date}"
           "&hourly=pm2_5,pm10,ozone,nitrogen_dioxide&timezone=Asia%2FShanghai")
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "nanning-suhi-app/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read())
    except Exception:  # noqa: BLE001
        return {}

    hourly = data.get("hourly") or {}
    out = {}
    for k, v in hourly.items():
        if k == "time" or not v:
            continue
        vals = [x for x in v if x is not None]
        if vals:
            out[f"{k}_mean"] = round(sum(vals) / len(vals), 2)
    return out