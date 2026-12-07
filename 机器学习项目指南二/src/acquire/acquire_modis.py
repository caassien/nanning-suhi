"""采集 MODIS 地表温度（MOD11A1 Terra / MYD11A1 Aqua）。

输出: data/modis_lst.csv
字段: grid_id, lon, lat, date, platform, overpass, lst_day_c, lst_night_c,
      qc_day, qc_night, tile
"""
from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from common import (
    BBOX,
    DATA,
    CogReader,
    build_grid,
    lonlat_to_pixel,
    stac_search,
)

COLLECTION = "modis-11A1-061"
# LST 定标：DN * 0.02 - 273.15 = 摄氏度
LST_SCALE = 0.02
KELVIN = 273.15


def daterange(start, end):
    d0 = datetime.strptime(start, "%Y-%m-%d")
    d1 = datetime.strptime(end, "%Y-%m-%d")
    step = 1 if d1 >= d0 else -1
    cur = d0
    while (cur - d1).days * step <= 0:
        yield cur.strftime("%Y-%m-%d")
        cur += timedelta(days=step)


def platform_of(item_id):
    return "Terra" if item_id.startswith("MOD") else "Aqua"


def decimate(items, max_n, rng):
    """STAC 单个 collection+窗口可能返回上千条，抽样控制采集量。"""
    if len(items) <= max_n:
        return items
    idx = np.linspace(0, len(items) - 1, max_n).astype(int)
    return [items[i] for i in idx]


def run(start, end, max_scenes, out_path, with_qc=True):
    lats, lons = build_grid(BBOX, step=0.01)
    print(f"网格: {len(lats)} x {len(lons)} = {len(lats) * len(lons)} 个格点")

    dates = list(daterange(start, end))
    print(f"日期: {dates[0]} .. {dates[-1]}  共 {len(dates)} 天")

    # 一次检索整段时间，之后按日分组
    features = stac_search(
        COLLECTION, f"{start}T00:00:00Z/{end}T23:59:59Z", bbox=BBOX, limit=5000
    )
    print(f"STAC 返回 {len(features)} 景")

    by_date = {}
    for f in features:
        d = f["properties"]["start_datetime"][:10]
        by_date.setdefault(d, []).append(f)

    ok_dates = [d for d in sorted(by_date) if d in set(dates)]
    print(f"覆盖到 {len(ok_dates)} 天，其中有双平台的天数: "
          f"{sum(1 for d in ok_dates if len(by_date[d]) >= 2)}")

    # 按日期抽样，保证两头都覆盖
    rng = np.random.default_rng(42)
    if len(ok_dates) > max_scenes:
        idx = np.linspace(0, len(ok_dates) - 1, max_scenes).astype(int)
        pick = [ok_dates[i] for i in idx]
    else:
        pick = ok_dates
    print(f"本次采集 {len(pick)} 天")

    rows = []
    scene_stats = []
    for di, date in enumerate(pick, 1):
        items = by_date[date]
        print(f"  [{di}/{len(pick)}] {date}  {len(items)} 景", end="", flush=True)
        got = 0
        for item in items:
            tag = item["id"][:8]
            try:
                rd = CogReader(item["assets"]["LST_Day_1km"]["href"])
            except Exception as exc:  # noqa: BLE001
                print(f"  {tag} 打开失败 {type(exc).__name__}", end="")
                continue

            # 先用单波段的几何判断研究区是否落在本瓦片，避免白读整景
            prows = [lonlat_to_pixel(rd, BBOX[0], lat)[0] for lat in lats]
            pcols = [lonlat_to_pixel(rd, lon, BBOX[1])[1] for lon in lons]
            if (max(prows) < 0 or min(prows) >= rd.height
                    or max(pcols) < 0 or min(pcols) >= rd.width):
                print(f"  {tag} 不在瓦片范围", end="")
                continue

            try:
                rn = CogReader(item["assets"]["LST_Night_1km"]["href"])
            except Exception as exc:  # noqa: BLE001
                print(f"  {tag} 夜间波段失败 {type(exc).__name__}", end="")
                continue
            qd = qn = None
            if with_qc:
                try:
                    if "QC_Day" in item["assets"]:
                        qd = CogReader(item["assets"]["QC_Day"]["href"])
                    if "QC_Night" in item["assets"]:
                        qn = CogReader(item["assets"]["QC_Night"]["href"])
                except Exception:  # noqa: BLE001
                    qd = qn = None

            plat = platform_of(item["id"])

            # 研究区窗口。整幅 1200x1200 有 9 个分块，研究区通常只落在
            # 1-2 个分块内，读取量可降一个数量级。
            r0 = max(0, min(prows) - 2)
            r1 = min(rd.height, max(prows) + 3)
            c0 = max(0, min(pcols) - 2)
            c1 = min(rd.width, max(pcols) + 3)
            if r1 <= r0 or c1 <= c0:
                print("  窗口为空", end="")
                continue

            # LST 与 QC 的分块布局一致，但为稳妥仍各自读取
            day = rd.read_window(r0, c0, r1 - r0, c1 - c0)
            nite = rn.read_window(r0, c0, r1 - r0, c1 - c0)
            qday = (qd.read_window(r0, c0, r1 - r0, c1 - c0)
                    if qd is not None else None)
            qnite = (qn.read_window(r0, c0, r1 - r0, c1 - c0)
                     if qn is not None else None)
            if day.size == 0 or nite.size == 0:
                print("  窗口为空", end="")
                continue

            for i, lat in enumerate(lats):
                for j, lon in enumerate(lons):
                    r, c = lonlat_to_pixel(rd, lon, lat)
                    r -= r0
                    c -= c0
                    if not (0 <= r < day.shape[0] and 0 <= c < day.shape[1]):
                        continue
                    dv = int(day[r, c])
                    nv = int(nite[r, c]) if nite is not None else 0
                    day_c = dv * LST_SCALE - KELVIN if dv > 0 else None
                    night_c = nv * LST_SCALE - KELVIN if nv > 0 else None
                    if day_c is None and night_c is None:
                        continue
                    rows.append(
                        {
                            "grid_id": f"g{i:03d}_{j:03d}",
                            "lon": round(float(lon), 5),
                            "lat": round(float(lat), 5),
                            "date": date,
                            "platform": plat,
                            "lst_day_c": None if day_c is None else round(day_c, 2),
                            "lst_night_c": None if night_c is None else round(night_c, 2),
                            "qc_day": int(qday[r, c]) if qday is not None else "",
                            "qc_night": int(qnite[r, c]) if qnite is not None else "",
                            "tile": f"h{item['properties'].get('modis:horizontal-tile')}"
                                    f"v{item['properties'].get('modis:vertical-tile')}",
                        }
                    )
                    got += 1
            scene_stats.append(
                {"date": date, "platform": plat, "item_id": item["id"], "rows": got}
            )
        print(f"  有效 {got}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else [])
        if rows:
            w.writeheader()
            w.writerows(rows)
    print(f"\n写入 {out_path}  {len(rows)} 行")
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2024-01-01")
    ap.add_argument("--end", default="2025-12-31")
    ap.add_argument("--max-scenes", type=int, default=60,
                    help="最多采集多少天的场景（控制耗时）")
    ap.add_argument("--out", default=str(DATA / "modis_lst.csv"))
    ap.add_argument("--no-qc", action="store_true",
                    help="不采集 QC 波段（可显著减少请求数，避免限流）")
    args = ap.parse_args()
    run(args.start, args.end, args.max_scenes, Path(args.out),
        with_qc=not args.no_qc)


if __name__ == "__main__":
    main()