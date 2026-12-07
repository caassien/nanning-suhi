# 机器学习项目指南二：数据质量检查、整合与探索性分析

南宁地表热岛强度归因与预测 —— 第二阶段（数据集构建）。

**数据集报告**：[docs/数据集报告.docx](docs/数据集报告.docx) · [docs/数据集报告.md](docs/数据集报告.md)

## 环境

Python 3.9 及以上，在 PyCharm 中打开本项目后：

```bash
# 在 PyCharm 的 Terminal 中执行
pip install -r requirements.txt
```

本阶段需要 `numpy`、`pandas`、`matplotlib`。安装建议用国内镜像，直连 PyPI 速度极慢：

```bash
pip install -i https://pypi.tuna.tsinghua.edu.cn/simple numpy pandas matplotlib
```

## 运行顺序

五个步骤必须按顺序执行，后一步依赖前一步的产出。

```bash
cd 机器学习项目指南二

# 1. 采集五个数据源
python src/acquire/acquire_modis.py --start 2024-11-01 --end 2024-11-27 --max-scenes 10 --no-qc
python src/acquire/acquire_weather.py --start 2024-11-01 --end 2024-11-27 --stride 15
python src/acquire/acquire_landcover.py
python src/acquire/acquire_dem.py

# 2. 质量检查 -> docs/quality_report.json
python src/clean/quality_check.py

# 3. 多源整合 -> data/integrated.csv, docs/integration_report.json
python src/integrate/integrate.py

# 4. 探索性分析 -> figures/*.png, docs/eda_results.json
python src/eda/run_eda.py

# 5. 构建候选数据集 -> data/ds_*.csv, docs/candidates_table.csv
python src/datasets/build_candidates.py
```

在 PyCharm 里也可以直接右键各脚本 → Run，但**要注意工作目录**：脚本通过 `src/common.py` 里的 `ROOT` 定位项目根目录，因此在任意目录下运行都能找到 `data/`。

## 模块说明

| 文件 | 作用 |
|---|---|
| `src/common.py` | HTTP 请求（含 429 限流退避）、STAC 检索、COG/GeoTIFF 解析、MODIS 正弦投影换算 |
| `src/acquire/acquire_modis.py` | MODIS LST，输出 `data/modis_lst.csv` |
| `src/acquire/acquire_weather.py` | Open-Meteo 气象 + 空气质量，输出 `data/weather.csv`、`data/air_quality.csv` |
| `src/acquire/acquire_landcover.py` | ESA WorldCover 地类构成与景观指标，输出 `data/landcover.csv` |
| `src/acquire/acquire_dem.py` | Copernicus DEM 地形指标，输出 `data/dem.csv` |
| `src/acquire/acquire_landsat.py` | Landsat 30 m（本阶段未运行） |
| `src/clean/quality_check.py` | 完整性/重复/范围检查 |
| `src/integrate/integrate.py` | 按 `grid_id`(+`date`) 合并，统计匹配情况 |
| `src/eda/run_eda.py` | 五个分析问题 + 图表 |
| `src/datasets/build_candidates.py` | 八套候选数据集 |

## 实现要点

### 不依赖 GDAL / rasterio

所有栅格读取由 `src/common.py` 中的 `CogReader` 用标准库 + numpy 实现：解析 GeoTIFF 的 IFD、HTTP Range 读分块、zlib 解压。这在 PyCharm 里省掉了一个重量级依赖（`rasterio` 在部分环境安装困难）。

### 必须做请求节流

Planetary Computer 对高频请求返回 **HTTP 429**。`common.py` 中内置了 0.35 s 的最小请求间隔与指数退避重试。MODIS 采集默认不采 QC 波段（`--no-qc`），因为 QC 会让每景请求数翻倍，显著提高被限流的概率。

### 双卫星（Terra / Aqua）不能混用

同一天 Terra（约 10:30/22:30 过境）与 Aqua（约 13:30/01:30）各有一条记录，实测同像元夜间 LST 相差可达 1.58 °C。样本主键是 `(grid_id, date, platform)`，不是 `(grid_id, date)`。

### 瓦片跨界

南宁在 22.8°N 横跨 MODIS h27/h28 两个瓦片（正弦投影下瓦片经度范围随纬度收缩）。采集时先判断研究区是否落在本瓦片，不在则跳过，避免无谓请求。

### DEM 数据源为何用 NASADEM 而非 Copernicus

Copernicus DEM 的 COG 使用 TIFF `Predictor=3`（浮点水平预测器），zlib 解压后还需 GDAL 特有的逆预测步骤。纯标准库复现该步骤实测不可靠（约 30% 像元解出无效值）。NASADEM 是 `Predictor=1` + uint16，标准解压即得真实高程，实测南宁城区约 92.5 m，有效格点 2450/2500。

若后续要用 Copernicus DEM，需改用 `rasterio` 读取，或接入 GDAL。

## 已知问题（详见数据集报告 4.5 节）

1. **时间覆盖不足**：仅 2024 年 11–12 月共 10 个采集日（白天有效 7 天），无法做季节性分析，导致候选集 C/H 与 A/G 完全相同。
2. **QC 未采集**：为规避限流，`qc_day`/`qc_night` 全空，候选集 D 用云量+降水的晴空代理替代。
3. **Landsat 未采集**：缺少 30 m 验证与 NDVI/NDWI 特征。
4. **气象空间重复**：仅 16 个采样点就近匹配到 1587 格点，同一点被多个格点共用。

## 数据规模

| 文件 | 规模 | 说明 |
|---|---|---|
| `data/modis_lst.csv` | 22 617 行 | MODIS LST，10 个观测日 |
| `data/weather.csv` | 976 行 | 气象，16 采样点 |
| `data/air_quality.csv` | 976 行 | 空气质量 |
| `data/landcover.csv` | 2 500 行 | 地表覆盖（50×50 全域） |
| `data/dem.csv` | 2 450 行 | NASADEM 地形 |
| `data/integrated.csv` | 22 003 × 52 | 整合宽表 |
| `data/ds_A.csv` | 15 331 × 52 | 候选集 A（主方案，白天） |
| `data/ds_B.csv` | 19 801 × 52 | 候选集 B（夜间） |
| `data/ds_F.csv` | 5 452 × 52 | 候选集 F（城区及近郊） |

## 一键重跑

数据采集完成后，后续步骤可一键执行：

```bash
python run_all.py
```

依次运行质量检查 → 整合 → EDA → 候选数据集 → 报告导出。

## 复现报告

```bash
pip install python-docx markdown
python export_report.py
```

从 `docs/数据集报告.md` 生成 `docs/数据集报告.docx` 与 `.html`。