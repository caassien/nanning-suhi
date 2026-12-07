#!/usr/bin/env python3
"""开题前数据可行性验证：确认每个候选数据源的真实可用性。

运行: python3 verify_sources.py
"""
import json
import math
import struct
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor

UA = "nanning-suhi-research/0.1 (course project)"
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
SIGN = "https://planetarycomputer.microsoft.com/api/sas/v1/sign"

# 南宁市区中心（青秀区）
CENTER = (22.817, 108.366)
BBOX = [108.15, 22.55, 108.65, 23.05]

R_EARTH = 6371007.181  # MODIS 正弦投影球半径


def get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=timeout).read()


def post(url, payload, timeout=60):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"User-Agent": UA, "Content-Type": "application/json"},
    )
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def search(collection, datetime_range, query=None, limit=50):
    payload = {
        "collections": [collection],
        "bbox": BBOX,
        "datetime": datetime_range,
        "limit": limit,
    }
    if query:
        payload["query"] = query
    return post(f"{STAC}/search", payload)


def sign(href):
    """Planetary Computer 的 blob 存储需要签名；sign 端点对完整 href 签名。"""
    url = f"{SIGN}?href={urllib.parse.quote(href, safe='')}"
    return json.loads(get(url))["href"]


def range_read(signed_url, offset, length, timeout=60):
    req = urllib.request.Request(
        signed_url,
        headers={"User-Agent": UA, "Range": f"bytes={offset}-{offset + length - 1}"},
    )
    return urllib.request.urlopen(req, timeout=timeout).read()


IFD_TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 11: 4, 12: 8, 16: 8}


def read_tiff_ifd(url):
    """纯标准库解析 COG 的 GeoTIFF 标签，不依赖 rasterio/GDAL。"""
    header = range_read(url, 0, 16)
    bo = "<" if header[:2] == b"II" else ">"
    ifd_off = struct.unpack(bo + "I", header[4:8])[0]
    ifd = range_read(url, ifd_off, 2 + 12 * 64)
    n = struct.unpack(bo + "H", ifd[:2])[0]
    tags = {}
    for i in range(n):
        e = ifd[2 + 12 * i : 2 + 12 * i + 12]
        tag, typ, cnt = struct.unpack(bo + "HHI", e[:8])
        size = IFD_TYPE_SIZE.get(typ, 4)
        total = cnt * size
        raw = e[8:12]
        if total <= 4:
            data = raw[:total]
        else:
            data = range_read(url, struct.unpack(bo + "I", raw)[0], total)
        if typ == 3:
            tags[tag] = struct.unpack(bo + "%dH" % cnt, data)
        elif typ == 4:
            tags[tag] = struct.unpack(bo + "%dI" % cnt, data)
        elif typ == 12:
            tags[tag] = struct.unpack(bo + "%dd" % cnt, data)
        elif typ == 2:
            tags[tag] = data.decode("ascii", "replace")
    return bo, tags


def modis_pixel_colrow(tags, lat, lon):
    """经纬度 -> MODIS 正弦投影像元行列。"""
    scale = tags[33550]
    tie = tags[33922]
    x = R_EARTH * math.radians(lon) * math.cos(math.radians(lat))
    y = R_EARTH * math.radians(lat)
    col = (x - tie[3]) / scale[0]
    row = (tie[4] - y) / scale[1]
    return int(col), int(row)


def sample_modis_lst(item, lat, lon, band="LST_Day_1km"):
    """读取 MODIS LST 单像元，返回摄氏度（无效返回 None）。"""
    url = sign(item["assets"][band]["href"])
    bo, tags = read_tiff_ifd(url)
    width, height = tags[256][0], tags[257][0]
    tw, th = tags[322][0], tags[323][0]
    across = (width + tw - 1) // tw
    offsets, counts = tags[324], tags[325]
    col, row = modis_pixel_colrow(tags, lat, lon)
    if not (0 <= col < width and 0 <= row < height):
        return None, "outside_tile"
    ti = (row // th) * across + (col // tw)
    tile = zlib.decompress(range_read(url, offsets[ti], counts[ti]))
    p = (row % th) * tw + (col % tw)
    raw = struct.unpack(bo + "H", tile[2 * p : 2 * p + 2])[0]
    if raw == 0:
        return None, "nodata"
    return raw * 0.02 - 273.15, "ok"


def main():
    print("=" * 72)
    print("数据源可行性验证 — 南宁地表热岛研究")
    print("=" * 72)

    # ---------- 1. MODIS LST (1km) ----------
    print("\n[1] NASA MODIS LST 1km — Planetary Computer STAC")
    for season, rng in [
        ("雨季 7月", "2024-07-01T00:00:00Z/2024-07-31T23:59:59Z"),
        ("旱季 11月", "2024-11-01T00:00:00Z/2024-11-30T23:59:59Z"),
    ]:
        fc = search("modis-11A1-061", rng, limit=300)
        feats = fc.get("features", [])
        h27 = [f for f in feats if f["properties"].get("modis:horizontal-tile") == 27]
        print(f"  {season}: 共 {len(feats)} 景, h27v06 瓦片 {len(h27)} 景")
        ok = 0
        n = min(len(h27), 6)
        for item in h27[:n]:
            sat = item["id"].split(".")[0]
            try:
                v, st = sample_modis_lst(item, *CENTER)
                if st == "ok":
                    ok += 1
                    print(f"     {item['properties']['start_datetime'][:10]}  {sat}  {v:6.2f} °C")
                else:
                    print(f"     {item['properties']['start_datetime'][:10]}  {sat}  {st}")
            except Exception as exc:
                print(f"     {item['properties']['start_datetime'][:10]}  {sat}  ERR {type(exc).__name__}")
        print(f"     -> 有效 {ok}/{n}")

    # ---------- 2. Landsat 9 热红外 ----------
    print("\n[2] Landsat 9 C2L2 热红外 (30m) — st_b10")
    fc = search(
        "landsat-c2-l2",
        "2024-01-01T00:00:00Z/2025-12-31T23:59:59Z",
        query={"eo:cloud_cover": {"lt": 15}},
        limit=100,
    )
    feats = fc.get("features", [])
    print(f"  云量<15% 的影像: {len(feats)} 景")
    from collections import Counter

    months = Counter(f["properties"]["datetime"][:7] for f in feats)
    print(f"  月度分布: {dict(sorted(months.items()))}")
    if feats:
        f0 = max(feats, key=lambda x: x["properties"]["datetime"])
        print(f"  最新一景: {f0['properties']['datetime'][:10]}  云量 {f0['properties']['eo:cloud_cover']:.1f}%")
        print(f"  可用波段: {[k for k in f0['assets'] if k.startswith(('blue','green','red','nir','swir','lwir','st_'))]}")
        # st_b10 是 USGS 产品级地表温度（Kelvin, scale 0.00341802, offset 149.0）
        if "lwir11" in f0["assets"]:
            a = f0["assets"]["lwir11"]
            print(f"  lwir11 缩放: scale={a.get('raster:bands',[{}])[0].get('scale')} "
                  f"offset={a.get('raster:bands',[{}])[0].get('offset')} "
                  f"nodata={a.get('raster:bands',[{}])[0].get('nodata')}")

    # ---------- 3. 地表覆盖 ----------
    print("\n[3] ESA WorldCover 10m 地表覆盖")
    fc = search("esa-worldcover", "2021-01-01T00:00:00Z/2021-12-31T23:59:59Z", limit=5)
    wc = fc.get("features", [])
    print(f"  瓦片数: {len(wc)}")
    if wc:
        print(f"  资产: {list(wc[0]['assets'])}")
        try:
            u = sign(wc[0]["assets"]["map"]["href"])
            _, tags = read_tiff_ifd(u)
            print(f"  栅格尺寸: {tags.get(256)} x {tags.get(257)}  压缩: {tags.get(259)}")
        except Exception as exc:
            print(f"  读取失败: {type(exc).__name__} {exc}")

    # ---------- 4. DEM ----------
    print("\n[4] Copernicus DEM GLO-30 高程")
    # DEM 是静态产品，STAC 里的时间范围按年给；只查单月会返回 0 条
    fc = search("cop-dem-glo-30", "2021-01-01T00:00:00Z/2021-12-31T23:59:59Z", limit=10)
    dem = fc.get("features", [])
    print(f"  瓦片数: {len(dem)}")
    for item in dem:
        print(f"     {item['id']}")
    if dem:
        print(f"  资产: {list(dem[0]['assets'])}")

    # ---------- 5. 双卫星同像元差异 ----------
    print("\n[5] Terra vs Aqua 同像元对比（为何样本键要含 platform）")
    fc = search("modis-11A1-061", "2025-02-01T00:00:00Z/2025-02-28T23:59:59Z", limit=300)
    h27 = [f for f in fc.get("features", [])
           if f["properties"].get("modis:horizontal-tile") == 27]
    from collections import defaultdict
    by_date = defaultdict(dict)
    for item in h27:
        d = item["properties"]["start_datetime"][:10]
        by_date[d][item["id"].split(".")[0]] = item
    shown = 0
    for d, sats in sorted(by_date.items(), reverse=True):
        if "MOD11A1" in sats and "MYD11A1" in sats and shown < 2:
            vals = {}
            for sat, item in sats.items():
                try:
                    v, st = sample_modis_lst(item, *CENTER, band="LST_Night_1km")
                    vals[sat] = v if st == "ok" else None
                except Exception:
                    vals[sat] = None
            t, a = vals.get("MOD11A1"), vals.get("MYD11A1")
            if t is not None and a is not None:
                print(f"  {d}  夜间 LST:  Terra={t:6.2f} °C  Aqua={a:6.2f} °C  差={t - a:+.2f} °C")
                shown += 1
    if not shown:
        print("  （本次抽样未命中同日均有效的双平台观测）")

    print("\n" + "=" * 72)
    print("验证完成")
    print("=" * 72)


if __name__ == "__main__":
    main()