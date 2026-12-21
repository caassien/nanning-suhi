"""核心预测逻辑：与 GUI 解耦，便于单独测试。

依赖只有 Python 标准库 + numpy。
不使用 sklearn / scipy / pandas —— 模型是「标准scaler + 线性回归」，
用 numpy 直接算即可，结果与 sklearn 逐位一致（见 model_numpy.py）。

模型来自 03-建模实验 的岭回归（alpha=100）+ 日期趋势特征。
"""
from __future__ import annotations

import csv
import json
import math
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import model_numpy as M

APP_DIR = Path(__file__).resolve().parent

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

# 热风险分级
RISK_LEVELS = [
    (20.0, "低", "#2e7d32", "地表温度较低，热风险小"),
    (23.0, "中", "#f9a825", "地表温度中等，注意午后户外活动"),
    (26.0, "高", "#ef6c00", "地表温度偏高，减少长时间户外暴露"),
    (99.0, "极高", "#c62828", "地表温度很高，存在明显热风险"),
]

# 训练集目标值范围，用于输出裁剪
TRAIN_TARGET_MIN = 12.25
TRAIN_TARGET_MAX = 34.35

# 关键输入的训练取值范围
INPUT_RANGES = {
    "temperature_2m_max": (16.0, 33.1),
    "temperature_2m_min": (2.0, 26.0),
    "temperature_2m_mean": (11.0, 26.9),
    "lc_built_frac": (0.0, 0.95),
    "lc_tree_frac": (0.0, 1.0),
    "elev_mean": (65.8, 403.4),
}

ModelError = M.ModelError


def load_model():
    """加载模型参数（纯 JSON + numpy）。"""
    return M.load_params()


def risk_level(lst_c):
    for threshold, name, color, desc in RISK_LEVELS:
        if lst_c < threshold:
            return name, color, desc
    return RISK_LEVELS[-1][1], RISK_LEVELS[-1][2], RISK_LEVELS[-1][3]


def check_input_range(record: dict) -> list[str]:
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


def clip_prediction(value: float):
    if value < TRAIN_TARGET_MIN:
        return TRAIN_TARGET_MIN, True
    if value > TRAIN_TARGET_MAX:
        return TRAIN_TARGET_MAX, True
    return value, False


def _doy_from_date(date_str):
    try:
        return datetime.strptime(str(date_str), "%Y-%m-%d").timetuple().tm_yday
    except (ValueError, TypeError):
        return 330


def build_vector(record: dict, params: dict):
    """把一条记录转成与 params["features"] 对齐的数值向量。

    缺失字段用训练中位数填补（不是 0），并返回缺失字段列表。
    """
    feats = params["features"]
    med = params.get("impute_median") or {}

    row = dict(record)
    if "_doy" in feats and "_doy" not in row:
        row["_doy"] = _doy_from_date(row.get("date"))

    missing = []
    values = []
    for f in feats:
        v = row.get(f)
        if v is None or (isinstance(v, float) and math.isnan(v)):
            missing.append(f)
            v = med.get(f, 0.0)
        try:
            values.append(float(v))
        except (TypeError, ValueError):
            missing.append(f)
            values.append(float(med.get(f, 0.0)))
    return values, missing


def predict_one(bundle, record: dict) -> dict:
    feats = bundle["features"]
    values, missing = build_vector(record, bundle)
    try:
        raw = M.predict_raw(bundle, values)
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


def predict_rows(bundle, rows: list[dict]) -> list[dict]:
    """批量预测。返回每条记录的预测结果字典。"""
    out = []
    for rec in rows:
        values, _ = build_vector(rec, bundle)
        raw = M.predict_raw(bundle, values)
        lst, clipped = clip_prediction(raw)
        level, _, _ = risk_level(lst)
        out.append({
            "预测LST_C": round(lst, 2),
            "热风险": level,
            "原始输出": round(raw, 2),
            "已裁剪": clipped,
        })
    return out


def feature_contributions(bundle, record: dict, topn: int = 10):
    """逐特征贡献，返回 ([(特征, 贡献)], 截距)。"""
    values, _ = build_vector(record, bundle)
    return M.feature_contributions(bundle, values, topn), bundle["intercept"]


# ----------------------------------------------------------------------
# CSV 读写（用标准库 csv，不依赖 pandas）
# ----------------------------------------------------------------------
def read_csv(path) -> tuple[list[str], list[dict]]:
    """读取 CSV，自动尝试 UTF-8 与 GBK。

    返回 (列名列表, 行字典列表)。失败时抛 ValueError。
    """
    path = Path(path)
    last_err = None
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            with open(path, newline="", encoding=enc) as fh:
                sample = fh.read(4096)
                fh.seek(0)
                try:
                    dialect = csv.Sniffer().sniff(sample, delimiters=",;\\t")
                except csv.Error:
                    dialect = csv.excel
                reader = csv.DictReader(fh, dialect=dialect)
                rows = list(reader)
                if reader.fieldnames is None:
                    raise ValueError("文件没有表头行")
                return list(reader.fieldnames), rows
        except UnicodeDecodeError as exc:
            last_err = exc
            continue
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"无法解析该文件：{exc}") from exc
    raise ValueError(f"文件编码无法识别：{last_err}")


def write_csv(path, fieldnames: list[str], rows: list[dict]):
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def coerce_row(row: dict) -> dict:
    """把 CSV 里的字符串转成数值（能转就转，转不了保留原值）。"""
    out = {}
    for k, v in row.items():
        if k is None:
            continue
        if v is None or v == "":
            out[k] = None
            continue
        try:
            out[k] = float(v)
        except (TypeError, ValueError):
            out[k] = v
    return out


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