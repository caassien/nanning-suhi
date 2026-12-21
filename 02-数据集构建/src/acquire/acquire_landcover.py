"""采集 ESA WorldCover 10m 地表覆盖，统计每个 1km 格点的地类构成与景观格局。

输出: data/landcover.csv
字段: grid_id, lon, lat, 各类地类占比, 斑块密度, 香农多样性, 最大斑块占比

WorldCover 类别编码（ESA 官方）:
  10 树cover  20 灌木  30 草地  40 耕地  50 建成区  60 裸地/稀疏
  70 雪/冰    80 永久水体  90 湿地  95 红树林  100 苔藓
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from common import BBOX, DATA, CogReader, build_grid, stac_search

COLLECTION = "esa-worldcover"

CLASS_NAMES = {
    10: "tree", 20: "shrub", 30: "grass", 40: "crop", 50: "built",
    60: "bare", 70: "snow", 80: "water", 90: "wetland",
    95: "mangrove", 100: "moss",
}


def lonlat_to_worldcover_pixel(reader, lon, lat, bounds):
    """WorldCover 为 EPSG:4326 地理网格，直接用标定的 transform。"""
    left, top = bounds
    sc = reader.scale
    col = (lon - left) / sc[0]
    row = (top - lat) / sc[1]
    return int(round(row)), int(round(col))


def compute_landscape(cell):
    """在 1km 格点的像元矩阵上计算景观格局指标。"""
    flat = cell.ravel()
    flat = flat[flat > 0]
    if flat.size == 0:
        return None
    total = flat.size
    cnt = Counter(flat.tolist())
    props = {c: n / total for c, n in cnt.items()}

    # 香农多样性指数
    p = np.array(list(props.values()), dtype=float)
    shannon = float(-(p * np.log(p)).sum())

    # 最大斑块占比（用 4 邻域连通近似）
    largest = 0
    h, w = cell.shape
    for cls in cnt:
        mask = cell == cls
        # 简单连通成分计数（迭代法，格点尺寸小，可接受）
        seen = np.zeros_like(mask, dtype=bool)
        for r in range(h):
            for c in range(w):
                if mask[r, c] and not seen[r, c]:
                    stack = [(r, c)]
                    seen[r, c] = True
                    size = 0
                    while stack:
                        cr, cc = stack.pop()
                        size += 1
                        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                            nr, nc = cr + dr, cc + dc
                            if 0 <= nr < h and 0 <= nc < w and mask[nr, nc] and not seen[nr, nc]:
                                seen[nr, nc] = True
                                stack.append((nr, nc))
                    largest = max(largest, size)
    return {
        "props": props,
        "shannon": shannon,
        "largest_patch_frac": largest / total,
        "n_classes": len(cnt),
    }


def run(out_path, stride_px):
    lats, lons = build_grid(BBOX, step=0.01)
    print(f"网格: {len(lats)} x {len(lons)}")

    feats = stac_search(COLLECTION, "2021-01-01T00:00:00Z/2021-12-31T23:59:59Z", limit=10)
    if not feats:
        raise SystemExit("未找到 WorldCover 瓦片")
    item = feats[0]
    print(f"使用瓦片: {item['id']}")

    rd = CogReader(item["assets"]["map"]["href"])
    print(f"栅格: {rd.width} x {rd.height}, 压缩={rd.compression}")

    # 研究区在瓦片内的像元范围
    # WorldCover 瓦片按 3x3 度分块，tiepoint 给出左上角经纬度
    tp = rd.tiepoint
    sc = rd.scale
    # ModelTiepoint: (0,0,0, lon, lat, 0)
    lon_left, lat_top = tp[3], tp[4]

    # 只读研究区窗口，避免读整幅 36000x36000
    res_deg = sc[0]  # 度/像元
    c0 = int((BBOX[0] - lon_left) / res_deg)
    c1 = int((BBOX[2] - lon_left) / res_deg)
    r0 = int((lat_top - BBOX[3]) / res_deg)
    r1 = int((lat_top - BBOX[1]) / res_deg)
    print(f"研究区窗口: rows {r0}..{r1}, cols {c0}..{c1} "
          f"({r1 - r0} x {c1 - c0} 像元)")

    try:
        block = rd.read_window(r0, c0, r1 - r0, c1 - c0)
    except Exception as exc:  # noqa: BLE001
        print(f"读取失败（{type(exc).__name__}），改用窗口内逐格点读取")
        block = None

    rows = []
    for i, lat in enumerate(lats):
        for j, lon in enumerate(lons):
            # 该格点对应的 WorldCover 像元窗口
            cr = int((lat_top - lat) / res_deg) - r0
            cc = int((lon - lon_left) / res_deg) - c0
            half = stride_px // 2
            if block is not None:
                rr0, rr1 = max(0, cr - half), min(block.shape[0], cr + half)
                cc0, cc1 = max(0, cc - half), min(block.shape[1], cc + half)
                cell = block[rr0:rr1, cc0:cc1]
            else:
                cell = rd.read_window(r0 + cr - half, c0 + cc - half,
                                      stride_px, stride_px)
            if cell.size == 0:
                continue
            ls = compute_landscape(cell)
            row = {
                "grid_id": f"g{i:03d}_{j:03d}",
                "lon": round(float(lon), 5),
                "lat": round(float(lat), 5),
            }
            if ls is None:
                row["valid_px"] = 0
                rows.append(row)
                continue
            row["valid_px"] = int(cell.size)
            for code, name in CLASS_NAMES.items():
                row[f"lc_{name}_frac"] = round(ls["props"].get(code, 0.0), 4)
            row["shannon"] = round(ls["shannon"], 4)
            row["largest_patch_frac"] = round(ls["largest_patch_frac"], 4)
            row["n_classes"] = ls["n_classes"]
            rows.append(row)
        if (i + 1) % 10 == 0:
            print(f"  {i + 1}/{len(lats)} 行完成", flush=True)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if rows:
        with out_path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    print(f"写入 {out_path}  {len(rows)} 行")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stride-px", type=int, default=100,
                    help="每个 1km 格点取多大的 WorldCover 窗口（像元）")
    ap.add_argument("--out", default=str(DATA / "landcover.csv"))
    args = ap.parse_args()
    run(Path(args.out), args.stride_px)


if __name__ == "__main__":
    main()