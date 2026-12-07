"""公共模块：HTTP、STAC 检索、COG 读取、坐标换算。

只用 Python 标准库 + numpy，不依赖 GDAL / rasterio。
所有采集脚本共用这里的实现。
"""
from __future__ import annotations

import gzip
import json
import math
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

import numpy as np

UA = "nanning-suhi-research/0.2 (course project)"
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
SIGN = "https://planetarycomputer.microsoft.com/api/sas/v1/sign"

# 研究区：南宁市域
BBOX = [108.15, 22.55, 108.65, 23.05]
# 城市中心（青秀区）
CENTER = (22.817, 108.366)

R_EARTH = 6371007.181  # MODIS 正弦投影球半径

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
FIGURES = ROOT / "figures"
DOCS = ROOT / "docs"
for d in (DATA, FIGURES, DOCS):
    d.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
# 全局限流：Planetary Computer 对高频请求返回 429
_MIN_INTERVAL = 0.35
_last_call = [0.0]


def _throttle():
    now = time.monotonic()
    wait = _MIN_INTERVAL - (now - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.monotonic()


def _request(url, data=None, headers=None, timeout=60, retries=5):
    hdrs = {"User-Agent": UA}
    if headers:
        hdrs.update(headers)
    last_exc = None
    for attempt in range(retries):
        _throttle()
        try:
            req = urllib.request.Request(url, data=data, headers=hdrs)
            return urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as exc:
            last_exc = exc
            # 429 限流 / 5xx 服务端临时故障：指数退避后重试
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                backoff = min(2 ** attempt * 2, 20)
                time.sleep(backoff)
                continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
    raise last_exc


def get_json(url, timeout=60):
    with _request(url, timeout=timeout) as r:
        return json.loads(r.read())


def get_bytes(url, timeout=60):
    with _request(url, timeout=timeout) as r:
        return r.read()


def range_read(url, offset, length, timeout=90, retries=3):
    """HTTP Range 读取，用于 COG 分块。"""
    headers = {"Range": f"bytes={offset}-{offset + length - 1}"}
    last_exc = None
    for attempt in range(retries):
        try:
            with _request(url, headers=headers, timeout=timeout) as r:
                return r.read()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
    raise last_exc


# --------------------------------------------------------------------------
# STAC
# --------------------------------------------------------------------------
def stac_search(collection, datetime_range, bbox=None, query=None, limit=500):
    payload = {
        "collections": [collection],
        "bbox": bbox or BBOX,
        "datetime": datetime_range,
        "limit": limit,
    }
    if query:
        payload["query"] = query
    body = json.dumps(payload).encode()
    with _request(
        f"{STAC}/search",
        data=body,
        headers={"Content-Type": "application/json"},
        timeout=120,
    ) as r:
        return json.loads(r.read()).get("features", [])


def sign_href(href):
    """Planetary Computer 的 blob 需要签名，sign 端点对完整 href 签名。"""
    url = f"{SIGN}?href={urllib.parse.quote(href, safe='')}"
    return get_json(url)["href"]


# --------------------------------------------------------------------------
# COG / GeoTIFF 读取（纯标准库）
# --------------------------------------------------------------------------
IFD_TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 11: 4, 12: 8, 16: 8}
IFD_TYPE_FMT = {3: "H", 4: "I", 11: "f", 12: "d", 16: "Q"}


class CogReader:
    """极简 COG 读取器：按行列读像元，自动处理分块与压缩。

    性能要点：每个 HTTP 往返约 1-2 秒，因此把 header + IFD + 溢出值
    合并成尽量少的请求，而不是每个 tag 单独拉一次。
    """

    def __init__(self, href, signed=True):
        self.url = sign_href(href) if signed else href
        self._cache = {}
        self._read_ifd()

    def _read_ifd(self):
        # 第 1 次：header + 主 IFD（一次拿 4KB，通常足够覆盖所有溢出值）
        head = range_read(self.url, 0, 4096)
        self.bo = "<" if head[:2] == b"II" else ">"
        ifd_off = struct.unpack(self.bo + "I", head[4:8])[0]
        # 若 IFD 不在已读范围内，单独补读
        if ifd_off + 2 + 12 * 128 > len(head):
            head = head + range_read(self.url, len(head), ifd_off + 2 + 12 * 128 - len(head))
        raw_ifd = head[ifd_off:]
        n = struct.unpack(self.bo + "H", raw_ifd[:2])[0]

        # 收集所有需要额外读取的溢出区块，合并成尽量少的请求
        pending = {}  # offset -> length
        entries = []
        for i in range(n):
            e = raw_ifd[2 + 12 * i : 2 + 12 * i + 12]
            tag, typ, cnt = struct.unpack(self.bo + "HHI", e[:8])
            size = IFD_TYPE_SIZE.get(typ, 4)
            total = cnt * size
            holder = e[8:12]
            if total <= 4:
                entries.append((tag, typ, cnt, holder[:total]))
            else:
                off = struct.unpack(self.bo + "I", holder)[0]
                if off + total <= len(head):
                    entries.append((tag, typ, cnt, head[off : off + total]))
                else:
                    pending[off] = total
                    entries.append((tag, typ, cnt, off))

        # 把相邻/相近的溢出块合并成一次连续读取
        blobs = {}
        if pending:
            offsets = sorted(pending)
            groups = []
            cur_start = offsets[0]
            cur_end = offsets[0] + pending[offsets[0]]
            for off in offsets[1:]:
                end = off + pending[off]
                if off <= cur_end + 8192:  # 间隙小于 8KB 就一起读
                    cur_end = max(cur_end, end)
                else:
                    groups.append((cur_start, cur_end))
                    cur_start, cur_end = off, end
            groups.append((cur_start, cur_end))
            for start, end in groups:
                blob = range_read(self.url, start, end - start)
                blobs[start] = blob

        def resolve(holder):
            if isinstance(holder, bytes):
                return holder
            off = holder
            for start, blob in blobs.items():
                if start <= off and off + pending[off] <= start + len(blob):
                    return blob[off - start : off - start + pending[off]]
            return b""

        self.tags = {}
        for tag, typ, cnt, holder in entries:
            data = resolve(holder)
            if typ in IFD_TYPE_FMT:
                try:
                    self.tags[tag] = struct.unpack(
                        self.bo + "%d%s" % (cnt, IFD_TYPE_FMT[typ]), data
                    )
                except struct.error:
                    continue
            elif typ == 2:
                self.tags[tag] = data.decode("ascii", "replace").rstrip("\x00")

        self.width = self.tags[256][0]
        self.height = self.tags[257][0]
        self.compression = self.tags.get(259, (1,))[0]
        bits = self.tags.get(258, (8,))[0]
        fmt = self.tags.get(339, (1,))[0]
        if fmt == 3:
            self.dtype = np.float32 if bits == 32 else np.float64
        else:
            self.dtype = (
                np.uint8 if bits == 8 else np.uint16 if bits == 16 else np.uint32
            )
        # Predictor: 1=无, 2=水平差分(整型), 3=浮点水平差分
        self.predictor = self.tags.get(317, (1,))[0]

        self.tiled = 322 in self.tags
        if self.tiled:
            self.tw = self.tags[322][0]
            self.th = self.tags[323][0]
            self.across = (self.width + self.tw - 1) // self.tw
            self.tile_offsets = self.tags[324]
            self.tile_counts = self.tags[325]
            self.rows_per_strip = None
        else:
            self.tiled = False
            self.tw = self.th = None
            self.strip_offsets = self.tags[273]
            self.strip_counts = self.tags[279]
            self.rows_per_strip = self.tags[278][0]

        # 地理参考
        self.scale = self.tags.get(33550)  # ModelPixelScale
        self.tiepoint = self.tags.get(33922)  # ModelTiepoint
        self.geokeys = self.tags.get(34735)

    # ---- 解压 ----
    def _decompress(self, buf, expected_len=None):
        if self.compression == 1:
            raw = buf
        elif self.compression in (8, 32946, 50000):
            raw = zlib.decompress(buf)
        elif self.compression == 5:
            raw = buf
        else:
            raise NotImplementedError(f"不支持的压缩方式: {self.compression}")
        return self._undo_predictor(raw)

    def _undo_predictor(self, raw):
        """还原 TIFF Predictor。

        Predictor=2 (整型水平差分): 同一行内每个样本加上前一个样本。
        Predictor=3 (浮点水平差分): 按字节做水平差分，再按原 dtype 解释。

        Copernicus DEM 用的是 Predictor=3。不还原的话 float32 会被
        错误解释，解出 1e+36 之类的垃圾值。
        """
        pred = getattr(self, "predictor", 1)
        if pred == 1:
            return raw
        itemsize = np.dtype(self.dtype).itemsize
        width = self.tw if self.tiled else self.width
        nbytes = len(raw)
        row_bytes = width * itemsize
        if row_bytes <= 0 or nbytes % row_bytes != 0:
            # 尺寸对不上，放弃还原，按原始字节返回
            return raw
        nrows = nbytes // row_bytes
        arr = np.frombuffer(raw, dtype=np.uint8).reshape(nrows, row_bytes)
        # 沿每行做累积和（uint8 溢出即为 TIFF 规范要求的模 256 行为）
        rec = np.cumsum(arr, axis=1, dtype=np.uint8)
        return rec.tobytes()

    def _tile_bytes(self, ti):
        if ti in self._cache:
            return self._cache[ti]
        raw = range_read(self.url, self.tile_offsets[ti], self.tile_counts[ti])
        out = self._decompress(raw)
        self._cache[ti] = out
        return out

    def _strip_bytes(self, si):
        raw = range_read(self.url, self.strip_offsets[si], self.strip_counts[si])
        return self._decompress(raw)

    def read_window(self, row0, col0, rows, cols):
        """读取一个窗口，返回 numpy 数组。窗口会裁剪到影像范围。"""
        row1 = min(row0 + rows, self.height)
        col1 = min(col0 + cols, self.width)
        row0 = max(0, row0)
        col0 = max(0, col0)
        if row1 <= row0 or col1 <= col0:
            return np.zeros((0, 0), dtype=self.dtype)

        out = np.zeros((row1 - row0, col1 - col0), dtype=self.dtype)

        if self.tiled:
            tr0, tr1 = row0 // self.th, (row1 - 1) // self.th
            tc0, tc1 = col0 // self.tw, (col1 - 1) // self.tw
            for tr in range(tr0, tr1 + 1):
                for tc in range(tc0, tc1 + 1):
                    ti = tr * self.across + tc
                    if ti >= len(self.tile_offsets):
                        continue
                    arr = np.frombuffer(
                        self._tile_bytes(ti), dtype=self.dtype
                    ).reshape(self.th, self.tw)
                    r0 = max(row0, tr * self.th)
                    r1 = min(row1, tr * self.th + self.th)
                    c0 = max(col0, tc * self.tw)
                    c1 = min(col1, tc * self.tw + self.tw)
                    out[r0 - row0 : r1 - row0, c0 - col0 : c1 - col0] = arr[
                        r0 - tr * self.th : r1 - tr * self.th,
                        c0 - tc * self.tw : c1 - tc * self.tw,
                    ]
        else:
            rps = self.rows_per_strip
            s0, s1 = row0 // rps, (row1 - 1) // rps
            for si in range(s0, s1 + 1):
                arr = np.frombuffer(
                    self._strip_bytes(si), dtype=self.dtype
                ).reshape(-1, self.width)
                r0 = max(row0, si * rps)
                r1 = min(row1, si * rps + arr.shape[0])
                out[r0 - row0 : r1 - row0, :] = arr[
                    r0 - si * rps : r1 - si * rps, col0:col1
                ]
        return out

    def read_value(self, row, col):
        """读取单像元。"""
        win = self.read_window(row, col, 1, 1)
        if win.size == 0:
            return None
        return win[0, 0]


# --------------------------------------------------------------------------
# 坐标换算
# --------------------------------------------------------------------------
def lonlat_to_sinusoidal(lon, lat):
    """经纬度 -> MODIS 正弦投影 x,y（米）。"""
    x = R_EARTH * math.radians(lon) * math.cos(math.radians(lat))
    y = R_EARTH * math.radians(lat)
    return x, y


def lonlat_to_pixel(reader, lon, lat):
    """经纬度 -> 该 COG 的像元行列号（MODIS 正弦投影）。"""
    x, y = lonlat_to_sinusoidal(lon, lat)
    sc = reader.scale
    tp = reader.tiepoint
    col = (x - tp[3]) / sc[0]
    row = (tp[4] - y) / sc[1]
    return int(row), int(col)


def build_grid(bbox, step=0.01):
    """生成规则经纬度网格中心点。step 单位为度（0.01 ≈ 1.1 km）。"""
    lons = np.arange(bbox[0] + step / 2, bbox[2], step)
    lats = np.arange(bbox[1] + step / 2, bbox[3], step)
    return lats, lons


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))