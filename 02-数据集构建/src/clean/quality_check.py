"""数据质量检查：完整性、重复、范围、单位一致性。

对每个原始数据源输出一份检查结果（JSON），并打印摘要。
这些结果直接用于数据集报告的「数据质量与整合」一节。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from common import DATA, DOCS

# 各源的检查规则：字段 -> (允许范围, 说明)
RULES = {
    "modis_lst": {
        "key": ["grid_id", "date", "platform"],
        "ranges": {
            "lst_day_c": (-20, 70, "白天地表温度，中国境内合理区间"),
            "lst_night_c": (-30, 45, "夜间地表温度"),
            "lon": (108.0, 109.0, "研究区经度"),
            "lat": (22.4, 23.2, "研究区纬度"),
        },
        "required": ["grid_id", "date", "platform"],
    },
    "weather": {
        "key": ["grid_id", "date"],
        "ranges": {
            "temperature_2m_max": (-10, 50, "日最高气温"),
            "temperature_2m_min": (-20, 40, "日最低气温"),
            "wind_speed_10m_max": (0, 60, "日最大风速 m/s"),
            "cloud_cover_mean": (0, 100, "云量百分比"),
            "precipitation_sum": (0, 500, "日降水量 mm"),
            "relative_humidity_2m_mean": (0, 100, "相对湿度 %"),
        },
        "required": ["grid_id", "date"],
    },
    "air_quality": {
        "key": ["grid_id", "date"],
        "ranges": {
            "pm2_5_mean": (0, 1000, "PM2.5 μg/m³"),
            "pm10_mean": (0, 1500, "PM10 μg/m³"),
            "ozone_mean": (0, 500, "O₃ μg/m³"),
            "nitrogen_dioxide_mean": (0, 500, "NO₂ μg/m³"),
        },
        "required": ["grid_id", "date"],
    },
    "landcover": {
        "key": ["grid_id"],
        "ranges": {},
        "required": ["grid_id"],
    },
    "dem": {
        "key": ["grid_id"],
        "ranges": {
            "elev_mean": (-100, 2000, "高程 m"),
            "slope_mean": (0, 60, "坡度 度"),
        },
        "required": ["grid_id"],
    },
    "landsat": {
        "key": ["grid_id", "date"],
        "ranges": {
            "lst_c": (-30, 80, "地表温度"),
            "ndvi": (-1, 1, "归一化植被指数"),
            "ndwi": (-1, 1, "归一化水体指数"),
            "cloud_cover": (0, 100, "云量"),
        },
        "required": ["grid_id", "date"],
    },
}


def check_frame(name, df, rules):
    report = {
        "source": name,
        "rows": len(df),
        "columns": len(df.columns),
        "fields": list(df.columns),
        "missing": {},
        "duplicates": {},
        "out_of_range": {},
        "stats": {},
    }

    # 完整性
    for col in df.columns:
        n_null = int(df[col].isna().sum())
        if n_null:
            report["missing"][col] = {
                "count": n_null,
                "pct": round(100 * n_null / len(df), 2),
            }

    # 重复
    key = [k for k in rules.get("key", []) if k in df.columns]
    if key:
        dup = int(df.duplicated(subset=key).sum())
        report["duplicates"] = {"key": key, "count": dup,
                                "pct": round(100 * dup / len(df), 2) if len(df) else 0}

    # 范围
    for col, (lo, hi, desc) in rules.get("ranges", {}).items():
        if col not in df.columns:
            continue
        s = pd.to_numeric(df[col], errors="coerce")
        bad = int(((s < lo) | (s > hi)).sum())
        report["out_of_range"][col] = {
            "range": [lo, hi],
            "desc": desc,
            "count": bad,
            "pct": round(100 * bad / len(df), 2) if len(df) else 0,
        }
        report["stats"][col] = {
            "min": None if s.dropna().empty else round(float(s.min()), 3),
            "max": None if s.dropna().empty else round(float(s.max()), 3),
            "mean": None if s.dropna().empty else round(float(s.mean()), 3),
            "missing": int(s.isna().sum()),
        }

    return report


def main():
    reports = []
    print("=" * 78)
    print("数据质量检查")
    print("=" * 78)

    for name, rules in RULES.items():
        path = DATA / f"{name}.csv"
        if not path.exists():
            print(f"\n[{name}] 文件不存在，跳过: {path.name}")
            continue
        df = pd.read_csv(path)
        rep = check_frame(name, df, rules)
        reports.append(rep)

        print(f"\n[{name}]  {rep['rows']} 行 x {rep['columns']} 列")
        if rep["missing"]:
            worst = sorted(rep["missing"].items(),
                           key=lambda kv: -kv[1]["count"])[:3]
            print("  缺失最多的字段: " + ", ".join(
                f"{k}({v['count']}, {v['pct']}%)" for k, v in worst))
        else:
            print("  无缺失值")
        if rep["duplicates"].get("count"):
            print(f"  重复记录: {rep['duplicates']['count']} "
                  f"({rep['duplicates']['pct']}%) 键={rep['duplicates']['key']}")
        else:
            print("  无重复记录")
        oor = {k: v for k, v in rep["out_of_range"].items() if v["count"]}
        if oor:
            for k, v in oor.items():
                print(f"  超出合理范围 {k}: {v['count']} 条 "
                      f"(应在 {v['range']}, {v['desc']})")
        else:
            print("  所有数值字段在合理范围内")

    out = DOCS / "quality_report.json"
    out.write_text(json.dumps(reports, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(f"\n报告写入 {out}")


if __name__ == "__main__":
    main()