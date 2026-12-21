# 01 - 选题与采集：南宁地表热岛强度归因与预测

《机器学习项目实战》课程项目。以广西南宁市为研究区，利用多源卫星与气象数据，对地表温度（LST）建模，量化城市地表热岛强度（SUHI）的驱动因素。

本阶段（实践一）产出：开题报告 + 5 个公开数据源的可达性验证。

**开题报告**：[docs/开题报告.html](docs/开题报告.html) · [docs/开题报告.docx](docs/开题报告.docx) · [docs/开题报告.md](docs/开题报告.md)

## 研究问题

南宁市域按 1 km 网格划分，对每个格点预测其卫星观测的地表温度，并回答：

1. 城乡地表温差（SUHI）由哪些地表属性驱动——建成区、植被、水体、地形？
2. 在什么气象条件下热岛最强？
3. 哪个街区的热风险最高，绿化/通风干预应优先投向哪里？

## 为什么用卫星地表温度而不是气温

选题阶段做过一次实测（ERA5-Land 再分析气温，2024 年 6–8 月，南宁 10 个点位 90 天）：

| 对比方式 | 城区 − 郊区 ΔT |
|---|---|
| 城区 vs 全部郊区（含大明山 1247 m） | +1.46 °C ← 假象 |
| 城区 vs 低海拔郊区（剔除 1000 m 以上） | **+0.13 °C** ← 真实 |

含山地时那 1.46 °C 几乎完全由高程递减率解释。ERA5-Land 网格约 9 km，南宁建成区只占 1–2 个格点，**物理上无法分辨城市热岛**。因此目标变量改用卫星地表温度（MODIS 1 km / Landsat 30 m）。

## 数据源

共 5 个，全部由本仓库的 Python 程序从公开 API 采集，无现成数据集下载。

| # | 数据源 | 分辨率 | 用途 | 实测状态 |
|---|---|---|---|---|
| 1 | MODIS LST (MOD11A1/MYD11A1) | 1 km | 目标变量 y | ✅ 2024-07 共 124 景，11 月 122 景 |
| 2 | Landsat 9/8 C2L2 | 30 m | 高分辨率验证 + 植被/水体特征 | ✅ 云量<15% 共 35 景 |
| 3 | ESA WorldCover | 10 m | 地表覆盖构成 | ✅ 36000×36000 瓦片 |
| 4 | Copernicus DEM GLO-30 | 30 m | 高程混淆控制 | ✅ 2 个瓦片 |
| 5 | Open-Meteo 气象 + 空气质量 | 点位 | 当日气象背景 | ✅ 10 点位 × 92 天批量 |

数据入口均为公开 API：

- STAC 检索：`https://planetarycomputer.microsoft.com/api/stac/v1/search`
- COG 签名：`https://planetarycomputer.microsoft.com/api/sas/v1/sign?href=<urlencoded>`
- 历史气象：`https://archive-api.open-meteo.com/v1/archive`
- 空气质量：`https://air-quality-api.open-meteo.com/v1/air-quality`

## 已知的数据问题

这些问题都是实测出来的，不是预设的：

1. **雨季云掩蔽极重**：南宁 7 月白天 LST，城区 40×40 像元窗口内最差一景仅 5/100 个抽样像元有效，多数景次为 0。旱季 11 月 6 景中 4 景有效。
2. **双卫星不能混用**：同一天 Terra（约 10:30/22:30 过境）与 Aqua（约 13:30/01:30）各有一条记录。实测 2025-02-28 同一像元夜间值相差 **1.58 °C**。样本键必须是 `(grid_id, date, platform)`。
3. **瓦片跨界**：南宁在 22.8°N 横跨 MODIS h27/h28 两个瓦片（正弦投影下瓦片经度范围随纬度收缩），不能假定单一瓦片够用。
4. **Landsat 季节不均**：10 月 7 景、11 月 5 景，6 月 0 景、7 月 1 景。雨季几乎无可用观测。
5. **同日期多条 STAC 记录**：检索时若不去重，样本会被重复计入。

## 运行

### 环境

Python 3.9 及以上。**数据采集与验证脚本只使用标准库**，无需 GDAL、rasterio 或任何第三方包。

在 PyCharm 中打开本项目：

1. `File → Open` 选择项目根目录
2. `Settings → Project → Python Interpreter` 新建一个虚拟环境（venv，Python 3.9+）
3. 需要跑报告导出时，在 `Terminal` 里执行 `pip install -r requirements.txt`

只有 `export_report.py` 需要第三方包（`markdown`、`python-docx`）；`verify_sources.py` 装了零依赖也能跑。

### 验证数据源连通性

```bash
python3 verify_sources.py
```

在 PyCharm 里也可以直接右键 `verify_sources.py → Run 'verify_sources'`。

输出各数据源的连通性、影像数量、真实 LST 像元值与云掩蔽情况。全部请求走标准库 `urllib`，不需要额外配置。

### 重新导出开题报告

```bash
python3 export_report.py
```

从 `docs/开题报告.md` 生成 `docs/开题报告.html` 与 `docs/开题报告.docx`。改完 Markdown 源文件后重跑一次即可。

### PyCharm 常见问题

- **控制台中文乱码**：`Settings → Editor → File Encodings` 全部设为 `UTF-8`；`Help → Edit Custom VM Options` 加一行 `-Dfile.encoding=UTF-8`。
- **脚本跑很慢**：`verify_sources.py` 会实时请求 NASA/Planetary Computer，单次要读若干景影像。PyCharm 的 Run 窗口里能看到逐行输出，属正常现象。
- **网络超时**：脚本对每个请求设了超时。若某数据源偶尔失败会打印 `ERR`，重跑一次即可，不影响其他数据源。

## 坐标换算说明

MODIS 使用正弦投影（Sinusoidal），与经纬度换算：

```python
R = 6371007.181                       # 球半径
x = R * radians(lon) * cos(radians(lat))
y = R * radians(lat)
col = (x - tiepoint_x) / pixel_scale
row = (tiepoint_y - y) / pixel_scale
```

`tiepoint` 与 `pixel_scale` 从 GeoTIFF 标签读取（tag 33922 / 33550）。`verify_sources.py` 里有一个纯标准库实现的 COG 解析器，可直接复用。

## 目录结构

```
├── verify_sources.py      # 数据源可行性验证（已完成）
├── export_report.py       # 报告导出 Markdown -> HTML / DOCX
├── src/
│   ├── acquire/           # 各数据源采集脚本
│   ├── preprocess/        # 网格化、重采样、QC 筛选、特征构建
│   ├── features/          # 景观格局、指数计算
│   ├── models/            # 基线与各模型实现
│   └── evaluate/          # 评估与图表
├── data/                  # 采集数据（不纳入版本控制）
├── docs/                  # 开题报告三种格式
└── README.md
```

## 后续计划

1. 采集脚本：MODIS / Landsat / WorldCover / DEM / Open-Meteo 五个采集器
2. 预处理：统一到 1 km 网格，QC 筛选，构建 `(grid_id, date, platform)` 主键
3. 特征工程：地类比例、景观格局指标、地形量、光谱指数、气象与时间特征
4. 建模比较：3 个基线 + 随机森林 / XGBoost / 地理加权回归 / 混合效应模型
5. 评估：时间外推（2024 训练 → 2025 测试）+ 空间分块交叉验证

## 许可

课程作业项目，仅用于教学与学术研究。