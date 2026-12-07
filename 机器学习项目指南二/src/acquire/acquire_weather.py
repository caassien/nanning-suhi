"""采集 Open-Meteo 历史气象与空气质量（ERA5-Land / CAMS）。

输出:
  data/weather.csv        格点-日 气象
  data/air_quality.csv    格点-日 空气质量

两个源分开落盘，整合阶段再合并。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import BBOX, DATA, build_grid, get_json

ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
AIRQ = "https://air-quality-api.open-meteo.com/v1/air-quality"

DAILY_VARS = [
    "temperature_2m_max",
    "temperature_2m_min",
    "temperature_2m_mean",
    "wind_speed_10m_max",
    "wind_speed_10m_mean",
    "cloud_cover_mean",
    "precipitation_sum",
    "relative_humidity_2m_mean",
    "shortwave_radiation_sum",
]
HOURLY_VARS = ["pm2_5", "pm10", "ozone", "nitrogen_dioxide"]


def batch_coords(lats, lons, stride):
    """Open-Meteo 单个请求的点数有限，因此按网格抽样取点。

    grid_id 必须与 MODIS 的主网格一致，否则整合时无法按键匹配。
    这里用步长抽样，但保留真实的 (i, j) 索引，使 grid_id 与主表对齐。
    """
    pts = []
    for i in range(0, len(lats), stride):
        for j in range(0, len(lons), stride):
            pts.append((i, j, float(lats[i]), float(lons[j])))
    return pts


def fetch_weather(pts, start, end):
    """注意：不要指定 models=era5_land。

    era5_land 只提供温湿类变量，wind_speed / cloud_cover / precipitation /
    shortwave_radiation 会整列为空（实测 100% 缺失）。不指定 models 时
    Open-Meteo 自动选用覆盖这些变量的最佳模型。
    """
    lats = ",".join(str(p[2]) for p in pts)
    lons = ",".join(str(p[3]) for p in pts)
    url = (
        f"{ARCHIVE}?latitude={lats}&longitude={lons}"
        f"&start_date={start}&end_date={end}"
        f"&daily={','.join(DAILY_VARS)}"
        f"&timezone=Asia%2FShanghai"
    )
    data = get_json(url, timeout=180)
    return data if isinstance(data, list) else [data]


def fetch_air(pts, start, end):
    lats = ",".join(str(p[2]) for p in pts)
    lons = ",".join(str(p[3]) for p in pts)
    url = (
        f"{AIRQ}?latitude={lats}&longitude={lons}"
        f"&start_date={start}&end_date={end}"
        f"&hourly={','.join(HOURLY_VARS)}&timezone=Asia%2FShanghai"
    )
    data = get_json(url, timeout=180)
    return data if isinstance(data, list) else [data]


def run(start, end, stride, out_weather, out_air):
    lats, lons = build_grid(BBOX, step=0.01)
    pts = batch_coords(lats, lons, stride)
    print(f"气象采样点: {len(pts)} 个（每 {stride} 个格点取一个，错峰避免重复）")

    # Open-Meteo 多点查询上限约 100 点，分批
    BATCH = 50
    w_rows = []
    for k in range(0, len(pts), BATCH):
        chunk = pts[k : k + BATCH]
        print(f"  气象 {k + 1}..{k + len(chunk)} / {len(pts)}", flush=True)
        try:
            res = fetch_weather(chunk, start, end)
        except Exception as exc:  # noqa: BLE001
            print(f"    失败: {type(exc).__name__} {exc}")
            continue
        for (i, j, lat, lon), d in zip(chunk, res):
            daily = d.get("daily") or {}
            times = daily.get("time", [])
            for t_i, date in enumerate(times):
                row = {
                    "grid_id": f"g{i:03d}_{j:03d}",
                    "lon": round(lon, 5),
                    "lat": round(lat, 5),
                    "date": date,
                    "elevation_m": d.get("elevation"),
                }
                for v in DAILY_VARS:
                    vals = daily.get(v) or []
                    row[v] = vals[t_i] if t_i < len(vals) else None
                w_rows.append(row)
    write_csv(out_weather, w_rows)
    print(f"气象写入 {out_weather}  {len(w_rows)} 行")

    # 空气质量：逐时转成日聚合
    a_rows = []
    for k in range(0, len(pts), BATCH):
        chunk = pts[k : k + BATCH]
        print(f"  空气 {k + 1}..{k + len(chunk)} / {len(pts)}", flush=True)
        try:
            res = fetch_air(chunk, start, end)
        except Exception as exc:  # noqa: BLE001
            print(f"    失败: {type(exc).__name__} {exc}")
            continue
        for (i, j, lat, lon), d in zip(chunk, res):
            hourly = d.get("hourly") or {}
            times = hourly.get("time", [])
            agg = {}
            for t_i, ts in enumerate(times):
                date = ts[:10]
                bucket = agg.setdefault(
                    date, {v: [] for v in HOURLY_VARS}
                )
                for v in HOURLY_VARS:
                    vals = hourly.get(v) or []
                    val = vals[t_i] if t_i < len(vals) else None
                    if val is not None:
                        bucket[v].append(val)
            for date, bucket in sorted(agg.items()):
                row = {
                    "grid_id": f"g{i:03d}_{j:03d}",
                    "lon": round(lon, 5),
                    "lat": round(lat, 5),
                    "date": date,
                }
                for v in HOURLY_VARS:
                    vs = bucket[v]
                    row[f"{v}_mean"] = round(sum(vs) / len(vs), 3) if vs else None
                a_rows.append(row)
    write_csv(out_air, a_rows)
    print(f"空气写入 {out_air}  {len(a_rows)} 行")


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2024-01-01")
    ap.add_argument("--end", default="2025-12-31")
    ap.add_argument("--stride", type=int, default=10)
    ap.add_argument("--out-weather", default=str(DATA / "weather.csv"))
    ap.add_argument("--out-air", default=str(DATA / "air_quality.csv"))
    args = ap.parse_args()
    run(args.start, args.end, args.stride,
        Path(args.out_weather), Path(args.out_air))


if __name__ == "__main__":
    main()