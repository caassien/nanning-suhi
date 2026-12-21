"""采集 NASADEM 高程，统计每个 1km 格点的高程与地形指标。

输出: data/dem.csv
字段: grid_id, lon, lat, elev_mean, elev_std, slope_mean, aspect_sin, aspect_cos,
      relief_m, elev_p10, elev_p90

为何用 NASADEM 而非 Copernicus DEM：
  Copernicus DEM 的 COG 使用 TIFF Predictor=3（浮点水平预测器），
  解压后需 GDAL 特有的逆预测步骤。纯标准库复现该步骤可靠性不足，
  实测解出的高程约 30% 为无效值。NASADEM 是 uint16 + Predictor=1，
  标准 zlib 解压后即为真实高程，实测取值合理（南宁城区约 150 m）。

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

COLLECTION = "nasadem"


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
    # NASADEM 用负数（通常 -32768）表示 nodata 与水体。
    # 用掩膜把无效像元设为 NaN，保留二维形状供坡度计算。
    cell = np.where((cell > -1000) & (cell < 9000), cell, np.nan)
    if np.all(np.isnan(cell)):
        return None
    # 米/像元（经度方向随纬度收缩）
    dx = res_deg * 111320 * math.cos(math.radians(lat))
    dy = res_deg * 110540
    if cell.shape[0] < 2 or cell.shape[1] < 2:
        return {
            "elev_mean": float(np.nanmean(cell)),
            "elev_std": 0.0,
            "slope_mean": 0.0,
            "aspect_sin": 0.0,
            "aspect_cos": 0.0,
            "relief_m": float(np.nanmax(cell) - np.nanmin(cell)),
            "elev_p10": float(np.nanpercentile(cell, 10)),
            "elev_p90": float(np.nanpercentile(cell, 90)),
        }
    # 先填 NaN 再求梯度，避免整片传播
    filled = np.where(np.isnan(cell),
                      np.nanmean(cell), cell)
    gy, gx = np.gradient(filled, dy, dx)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    aspect = np.arctan2(-gx, gy)  # 弧度
    return {
        "elev_mean": float(np.nanmean(cell)),
        "elev_std": float(np.nanstd(cell)),
        "slope_mean": float(np.nanmean(slope)),
        "aspect_sin": float(np.nanmean(np.sin(aspect))),
        "aspect_cos": float(np.nanmean(np.cos(aspect))),
        "relief_m": float(np.nanmax(cell) - np.nanmin(cell)),
        "elev_p10": float(np.nanpercentile(cell, 10)),
        "elev_p90": float(np.nanpercentile(cell, 90)),
    }


def run(out_path, half_px):
    lats, lons = build_grid(BBOX, step=0.01)
    feats = stac_search(COLLECTION, "2000-01-01T00:00:00Z/2000-12-31T23:59:59Z",
                        limit=10)
    if not feats:
        raise SystemExit("未找到 NASADEM 瓦片")
    print(f"DEM 瓦片 {len(feats)} 个: {[f['id'] for f in feats]}")

    # 研究区横跨 N22 与 N23 两幅，按经纬度归属选瓦片
    readers = {}
    for f in feats:
        asset = "elevation" if "elevation" in f["assets"] else "data"
        try:
            readers[f["id"]] = CogReader(f["assets"][asset]["href"])
        except Exception as exc:  # noqa: BLE001
            print(f"  {f['id']} 打开失败: {type(exc).__name__}")

    rows = []
    miss = 0
    # 一次性把研究区整块读进来，再按格点切片。
    # 逐格点读取会产生上千次 Range 请求，实测极慢。
    blocks = {}
    for name, rd in readers.items():
        r_top, c_left = lonlat_to_pixel(rd, BBOX[0], BBOX[3])
        r_bot, c_right = lonlat_to_pixel(rd, BBOX[2], BBOX[1])
        rr0 = max(0, min(r_top, r_bot) - half_px)
        rr1 = min(rd.height, max(r_top, r_bot) + half_px)
        cc0 = max(0, min(c_left, c_right) - half_px)
        cc1 = min(rd.width, max(c_left, c_right) + half_px)
        if rr1 > rr0 and cc1 > cc0:
            print(f"  读取 {name} 窗口 rows {rr0}..{rr1} cols {cc0}..{cc1}"
                  f" ({rr1 - rr0} x {cc1 - cc0})", flush=True)
            try:
                blocks[name] = (rd, (rr0, cc0), rd.read_window(
                    rr0, cc0, rr1 - rr0, cc1 - cc0))
            except Exception as exc:  # noqa: BLE001
                print(f"  {name} 读取失败: {type(exc).__name__}")

    for i, lat in enumerate(lats):
        for j, lon in enumerate(lons):
            got = None
            for name, (rd, (rr0, cc0), block) in blocks.items():
                r, c = lonlat_to_pixel(rd, lon, lat)
                lr, lc = r - rr0, c - cc0
                if not (0 <= lr < block.shape[0] and 0 <= lc < block.shape[1]):
                    continue
                cell = block[lr - half_px: lr + half_px,
                             lc - half_px: lc + half_px]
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