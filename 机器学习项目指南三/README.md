# 机器学习项目指南三：模型训练、比较与改进

南宁地表热岛强度预测 —— 第三阶段（建模实验）。

**建模实验报告**：[docs/建模实验报告.docx](docs/建模实验报告.docx) · [docs/建模实验报告.md](docs/建模实验报告.md)

## 任务

输入某 1 km 格点在某观测日的地表属性、地形与气象条件，**回归预测白天地表温度（LST，°C）**。

数据来自指南二的 `ds_A`（全量白天，15 331 行 × 52 列），按日期做时间外推划分：

| 分组 | 观测日 | 样本数 |
|---|---|---|
| 训练集 | 2024-11-07、11-14、11-21、11-27、12-04 | 12 455 |
| 测试集 | 2024-12-24、12-31 | 2 876 |

## 环境

```bash
pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
```

> 直连 PyPI 极慢，务必用镜像。

## 运行

```bash
python src/step2_compare.py      # 步骤 1-2：2个参照 + 5种ML模型
python src/run_all_steps.py      # 步骤 3-9：调参、数据方案、案例、改进、稳定性、测试、保存
python src/make_figures.py       # 生成 6 张图表
python export_report.py          # 导出 DOCX / HTML
```

## 结果摘要

**初始比较**（7 个方法）：

| 方法 | 验证 RMSE | 验证 R²_within |
|---|---|---|
| 岭回归 | **1.952** | **0.624** |
| 梯度提升 | 3.305 | 0.533 |
| 随机森林 | 4.354 | 0.491 |
| 决策树 | 4.893 | 0.319 |
| 参照-气候态 | 5.235 | 0.000 |

**最终方案**（岭回归 alpha=100 + 日期趋势特征）：

| 指标 | 数值 |
|---|---|
| RMSE | **1.437 °C** |
| MAE | 1.082 °C |
| R² | 0.473 |
| R²_within | 0.627 |
| Bias | −0.700 °C |

## 三个关键实现要点

### 1. 必须防目标泄漏

`lst_night_c` 是同一天的夜间观测，与白天目标相关系数 **0.644**。若作为特征等于直接泄漏答案，已在 `common_model.py` 的 `FORBIDDEN` 集合中强制剔除。

坐标 `lon`/`lat` 同样剔除，避免空间泄漏。

### 2. 需要 R²_within 这个自定义指标

跨季节外推时，12 月下旬整体比训练期低约 5 °C，这个"季节水平差"模型无从预知，会把整体 R² 拉成负数，掩盖真实能力。

`R²_within` 先按观测日去均值，再看模型能否区分"同一天内哪个格点更热"——这正是热岛研究关心的问题。参照方法的该指标恒为 0，是有意义的下限。

### 3. 线性模型胜过树模型是有原因的

所有树模型 RMSE 都在 3.3–4.9，远差于岭回归的 1.95。根因是**树模型无法外推训练集目标范围之外的值**，而任务要求外推到更冷的 12 月下旬。这不是调参能解决的——随机森林调参后只从 4.354 降到 4.278。

## 目录结构

```
机器学习项目指南三/
├── src/
│   ├── common_model.py       # 数据加载、特征定义、划分、指标
│   ├── step2_compare.py      # 步骤 1-2
│   ├── step3_tuning.py       # 步骤 3（独立版）
│   ├── run_all_steps.py      # 步骤 3-9
│   └── make_figures.py       # 图表
├── models/final_model.joblib # 入选模型（3.7 KB）
├── results/                  # 各步骤 CSV
├── figures/                  # 6 张图
└── docs/                     # 报告与 JSON
```

## 读取已保存的模型

```python
import joblib
import pandas as pd

bundle = joblib.load("models/final_model.joblib")
model = bundle["model"]
features = bundle["features"]      # 含 _doy

df = pd.read_csv("data/ds_A.csv")
df["_doy"] = pd.to_datetime(df["date"]).dt.dayofyear
X = df[features].fillna(df[features].median())
pred = model.predict(X)
```

## 已知局限

1. **时间跨度只有 11–12 月**，模型靠日期趋势外推，超出训练时段会失准，残留 −0.70 °C 系统偏差。
2. **城区样本不足**：测试集城区仅 183 条（6.4%），MAE 1.94 °C 高于郊区 1.55 °C。
3. **依赖同日气象数据**：属"已知当天天气"场景，纯预报需先有可靠气象输入。
4. **地类特征未进重要性前十**：说明地表属性只解释空间差异的次要部分。

## 关于 xgboost / lightgbm

初次运行环境缺 `libomp`，`brew install libomp` 完成后两个库均可正常工作，已纳入模型比较：

| 方法 | 验证 RMSE | 验证 R²_within |
|---|---|---|
| 岭回归 | **1.952** | **0.624** |
| 梯度提升 (sklearn) | 3.305 | 0.533 |
| LightGBM | 3.474 | 0.516 |
| XGBoost | 3.985 | 0.405 |
| 随机森林 | 4.354 | 0.491 |
| K 近邻 | 4.443 | −0.658 |
| 决策树 | 4.893 | 0.319 |

共 **9 个方法**（2 参照 + 7 机器学习）。注意 LightGBM 与 XGBoost 同样输给岭回归——这不是实现质量问题，而是树模型无法外推训练集目标范围之外的值，在跨季节外推任务上存在固有限制。

若在别的机器上遇到 `Cannot load libxgboost.dylib`：

```bash
brew install libomp
export LDFLAGS=-L/opt/homebrew/opt/libomp/lib
export CPPFLAGS=-I/opt/homebrew/opt/libomp/include
```
