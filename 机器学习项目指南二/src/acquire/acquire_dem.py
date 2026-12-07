"""采集 Copernicus DEM GLO-30，统计每个 1km 格点的高程与地形指标。

输出: data/dem.csv
字段: grid_id, lon, lat, elev_mean, elev_std, slope_mean, aspect_sin, aspect_cos,
      relief_m, elev_p10, elev_p90

地形是热岛研究里必须显式控制的混淆变量：开题阶段实测证明，
不控制高程时城乡温差会被海拔差异伪造。
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from common import BBOX, DATA, CogReader, build_grid, stac_search

COLLECTION = "cop-dem-glo-30"


def lonlat_to_pixel(reader, lon, lat):
    """DEM 瓦片为 EPSG:4326 地理网格。"""
    tp = reader.tiepoint
    sc = reader.scale
    lon_left, lat_top = tp[3], tp[4]
    col = (lon - lon_left) / sc[0]
    row = (lat_top - lat) / sc[1]
    return int(round(row)), int(round(col))


def terrain_metrics(cell, res_deg, lat):
    """从一个格点的 DEM 小窗计算高程与地形指标。"""
    cell = cell.astype(float)
    if cell.size == 0:
        return None
    # 米/像元（经度方向随纬度收缩）
    dx = res_deg * 111320 * math.cos(math.radians(lat))
    dy = res_deg * 110540
    if cell.shape[0] < 2 or cell.shape[1] < 2:
        return {
            "elev_mean": float(cell.mean()),
            "elev_std": 0.0,
            "slope_mean": 0.0,
            "aspect_sin": 0.0,
            "aspect_cos": 0.0,
            "relief_m": float(cell.max() - cell.min()),
            "elev_p10": float(np.percentile(cell, 10)),
            "elev_p90": float(np.percentile(cell, 90)),
        }
    gy, gx = np.gradient(cell, dy, dx)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    aspect = np.arctan2(-gx, gy)  # 弧度
    return {
        "elev_mean": float(cell.mean()),
        "elev_std": float(cell.std()),
        "slope_mean": float(slope.mean()),
        "aspect_sin": float(np.sin(aspect).mean()),
        "aspect_cos": float(np.cos(aspect).mean()),
        "relief_m": float(cell.max() - cell.min()),
        "elev_p10": float(np.percentile(cell, 10)),
        "elev_p90": float(np.percentile(cell, 90)),
    }


def run(out_path, half_px):
    lats, lons = build_grid(BBOX, step=0.01)
    feats = stac_search(COLLECTION, "2021-01-01T00:00:00Z/2021-12-31T23:59:59Z",
                        limit=10)
    # DEM 是静态产品，按年归档；只查单月会返回空
    if not feats:
        raise SystemExit("未找到 DEM 瓦片")
    print(f"DEM 瓦片 {len(feats)} 个: {[f['id'] for f in feats]}")

    # 研究区横跨 N22 与 N23 两幅，按经纬度归属选瓦片
    readers = {}
    for f in feats:
        try:
            readers[f["id"]] = CogReader(f["assets"]["data"]["href"])
        except Exception as exc:  # noqa: BLE001
            print(f"  {f['id']} 打开失败: {type(exc).__name__}")

    rows = []
    miss = 0
    for i, lat in enumerate(lats):
        for j, lon in enumerate(lons):
            got = None
            for name, rd in readers.items():
                r, c = lonlat_to_pixel(rd, lon, lat)
                if 0 <= r < rd.height and 0 <= c < rd.width:
                    try:
                        cell = rd.read_window(r - half_px, c - half_px,
                                             half_px * 2, half_px * 2)
                    except Exception:  # noqa: BLE001
                        continue
                    if cell.size:
                        m = terrain_metrics(cell, rd.scale[0], lat)
                        if m:
                            got = (name, m)
                            break
            if got is None:
                miss += 1
                continue
            name, m = got
            row = {
                "grid_id": f"g{i:03d}_{j:03d}",
                "lon": round(float(lon), 5),
                "lat": round(float(lat), 5),
                "tile": name,
            }
            for k, v in m.items():
                row[k] = round(v, 3)
            rows.append(row)
        if (i + 1) % 10 == 0:
            print(f"  {i + 1}/{len(lats)} 行，累计 {len(rows)} 条", flush=True)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if rows:
        with out_path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    print(f"写入 {out_path}  {len(rows)} 行（未覆盖 {miss} 格点）")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--half-px", type=int, default=20,
                    help="每个格点取的 DEM 窗口半宽（像元）")
    ap.add_argument("--out", default=str(DATA / "dem.csv"))
    args = ap.parse_args()
    run(Path(args.out), args.half_px)


if __name__ == "__main__":
    main()