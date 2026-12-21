# 04 - 软件交付：南宁城市地表热环境评估系统

南宁地表热岛研究的桌面应用，预测指定格点的白天**地表温度（LST）**并给出热风险等级。

**最终项目报告**：[项目报告.docx](../项目报告.docx)
**代码仓库**：https://github.com/caassien/nanning-suhi

---

## 一、软件功能

| 功能 | 说明 |
|---|---|
| **三种数据输入** | ① 手动录入表单　② 导入本地 CSV　③ 从 Open-Meteo 公开 API 实时获取 |
| **模型预测** | 调用第三阶段训练的岭回归模型，输出地表温度 (°C) |
| **四项可视化** | 热风险分布、建成度-温度散点、预测温度排序曲线、单点特征贡献 |
| **热风险分级**（扩展） | 按预测温度划分低/中/高/极高四级 |
| **特征贡献分析**（扩展） | 分解线性模型系数，解释每个特征的贡献（°C 当量） |
| **批量预测与导出**（扩展） | 整表预测并导出带风险等级的 CSV |

## 二、环境要求

### 开发运行（源码方式）

- Python 3.9 或以上
- **macOS 上必须是带 Tk 8.6+ 的 Python**（系统自带 python3 是 Tk 8.5，会导致窗口空白）

> 界面空白是 macOS 上最容易踩的坑：进程在跑、不报错、窗口也出来了，
> 但里面什么都看不见。根因是系统 Python 绑定 Tk 8.5.9（2018 年版），
> 在 macOS 15 之后有渲染缺陷。解决办法：
> ```bash
> brew install python@3.12 python-tk@3.12
> /opt/homebrew/bin/python3.12 -c "import tkinter; print(tkinter.TkVersion)"  # 应 ≥ 8.6
> ```
> 详见 [打包说明_macOS.md](打包说明_macOS.md) 第一节。

- 依赖：

```bash
pip install -i https://pypi.tuna.tsinghua.edu.cn/simple numpy matplotlib
```

> **关于依赖**：本软件运行时只需要 `numpy` 与 `matplotlib`。
> 模型是「StandardScaler + Ridge 回归」，本质是一个线性变换，已从
> `final_model.joblib` 导出为 `resources/model_params.json`，
> 由 [app/model_numpy.py](app/model_numpy.py) 用纯 numpy 计算（与 sklearn 结果
> 差值 < 1e-14）。因此 **运行时不需要 sklearn / scipy / pandas / joblib**，
> 安装包体积也从 148 MB 降到 33 MB。
> 只有在重新训练模型时才需要完整的数据科学栈
> （见 [03-建模实验/requirements.txt](../03-建模实验/)）。

### 运行

```bash
cd 04-软件交付/app
python main.py
```

---

> ### ⚠️ 想做成 Windows 版？
>
> 桌面上交付的 `NanningSUHI-1.0.dmg` 是 **macOS 专用**的，Windows 打不开。
> PyInstaller 不支持跨平台编译，必须在 Windows 机器上重打一次。
>
> **一键做法**：在 Windows 上解压本项目，双击
> `04-软件交付\packaging\build_windows.bat` 即可。
>
> 完整说明（含只交源码的方案、Inno Setup 制作安装程序）见
> **[打包说明_Windows.md](打包说明_Windows.md)**。

---

## 三、打包成 Windows 可执行程序

> **重要说明**：本节流程必须在 **Windows** 机器上执行。
> PyInstaller 不支持跨平台编译，在 macOS/Linux 上无法生成 Windows 的 `.exe`。
> **推荐直接跑一键脚本 `packaging/build_windows.bat`**，本节的命令是它的展开版，
> 便于理解每一步在做什么、出错时排查。
>
> **本项目实际在 macOS 上完成交付**，产物为 `NanningSUHI.app` 与 `NanningSUHI-1.0.dmg`（**33 MB**）。
> macOS 打包流程见 [打包说明_macOS.md](打包说明_macOS.md)。
> 下方的 Windows 流程与脚本 `packaging/app.spec`、`packaging/installer.iss` 一并保留，供有 Windows 环境时使用。

## 实际交付产物（macOS）

| 文件 | 体积 | 说明 |
|---|---|---|
| `dist/NanningSUHI.app` | **66 MB** | 应用包，双击运行 |
| `NanningSUHI-1.0.dmg` | **33 MB** | 安装镜像（压缩后），拖入「应用程序」即可 |

两份产物均已通过 `packaging/verify_build.py` 的**实机验证**：
以子进程运行打包后的可执行文件，检查模型加载、单点预测、批量预测、
特征贡献四条链路，输出 `SELFTEST-PASS`。

macOS 下用 `packaging/app_macos.spec` 构建，详见 [打包说明_macOS.md](打包说明_macOS.md)。
安装方式：打开 dmg → 将应用拖入「应用程序」文件夹。

### 3.1 准备环境

在 Windows 10/11 上，安装 Python 3.9–3.12（**推荐 3.11**，兼容性最好）：

1. 从 https://www.python.org/downloads/ 下载并安装
2. 安装时**勾选 "Add python.exe to PATH"**
3. 打开命令提示符（cmd），验证：

```cmd
python --version
```

### 3.2 安装依赖

```cmd
cd 04-软件交付
pip install -i https://pypi.tuna.tsinghua.edu.cn/simple numpy matplotlib pyinstaller
```

> 用国内镜像，直连 PyPI 实测极慢。

验证 PyInstaller 可用：

```cmd
pyinstaller --version
```

### 3.3 构建可执行程序（onedir 模式）

作业要求**不能打包成单文件**，因此使用 `--onedir`（本项目的 `app.spec` 已按此配置写好）。

```cmd
pyinstaller packaging\app.spec --noconfirm
```

**产物位置**：

```
机器学习项目指南四/
├── build/                      # 中间文件，可删除
└── dist/
    └── NanningSUHI/
        ├── NanningSUHI.exe     # ← 主程序
        ├── resources/          # 模型与样例数据
        │   ├── model_params.json
        │   ├── sample_input.csv
        │   └── sample_batch.csv
        ├── _internal/          # Python 运行时与依赖库（PyInstaller 6.x）
        └── ...                 # 各类 .pyd / .dll
```

**验证启动**：双击 `dist\NanningSUHI\NanningSUHI.exe`，应打开主窗口。
若报错，用命令行运行可看到控制台输出：

```cmd
cd dist\NanningSUHI
NanningSUHI.exe
```

### 3.4 常见打包问题

| 现象 | 原因 | 解决 |
|---|---|---|
| 启动报"找不到模型文件" | `resources/` 未被打进去 | 确认 `app.spec` 的 `datas` 中含 `model_params.json`；检查 `dist\NanningSUHI\resources\` 是否存在 |
| 报 `ModuleNotFoundError: PIL` | 误把 PIL 排除了 | `matplotlib.colors` 硬依赖 PIL，不能放进 `excludes` |
| 窗口一闪而过 | GUI 程序无控制台看不到错误 | 临时把 `EXE(...)` 的 `console=False` 改为 `True` 重新打包，看报错 |
| 打包体积超过 100 MB | 混进了 sklearn/scipy | `app.spec` 已 `excludes` 掉 sklearn、scipy、pandas、PyQt、jupyter 等；确认没有其他地方 `import sklearn` |
| 杀毒软件误报 | PyInstaller 产物常见问题 | 已在 spec 中关闭 UPX 压缩可减少误报；仍有误报时添加白名单 |

**体积控制建议**：在一个**干净的虚拟环境**中打包，只装上面列出的依赖，避免把开发环境里的其他大库一起打进去。

```cmd
python -m venv venv_build
venv_build\Scripts\activate
pip install -i https://pypi.tuna.tsinghua.edu.cn/simple numpy matplotlib pyinstaller
pyinstaller packaging\app.spec --noconfirm
```

---

## 四、制作 Windows 安装程序

使用 **Inno Setup 6**（免费、开源、支持中文向导）。

### 4.1 安装 Inno Setup

下载地址：https://jrsoftware.org/isdl.php
下载 `innosetup-6.x.x.exe`，一路默认安装即可。

### 4.2 编译安装脚本

安装脚本已备好：`packaging/installer.iss`

**方式一：图形界面**

1. 双击打开 `packaging/installer.iss`（会由 Inno Setup 打开）
2. 菜单 `Build` → `Compile`（或按 `Ctrl+F9`）
3. 编译成功后提示 `Successful`

**方式二：命令行**

```cmd
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\installer.iss
```

**产物**：`dist\NanningSUHI_Setup_v1.0.exe`

### 4.3 安装向导已实现的两项要求

| 作业要求 | 实现方式 | 脚本位置 |
|---|---|---|
| **允许用户选择安装位置** | `DisableDirPage=no` 启用"选择目标位置"页面 | `installer.iss` 的 `[Setup]` 段 |
| **允许用户决定是否创建桌面快捷方式** | 定义 `desktopicon` 任务，默认勾选，用户可取消；快捷方式仅在勾选时创建 | `[Tasks]` 与 `[Icons]` 段 |

此外还提供了：开始菜单快捷方式、安装完成立即运行、标准卸载程序、中文向导界面。

### 4.4 验证安装程序

1. 双击 `dist\NanningSUHI_Setup_v1.0.exe`
2. 向导应依次出现：欢迎 → 选择安装位置（可改路径） → 附加任务（可取消桌面快捷方式） → 安装 → 完成
3. 检查安装目录下存在 `NanningSUHI.exe` 与 `resources\model_params.json`
4. 从开始菜单或桌面快捷方式启动，确认能正常打开

### 4.5 体积检查

```cmd
dir dist\NanningSUHI_Setup_v1.0.exe
```

作业要求安装程序 **< 100 MB**。若超出：

- 确认打包环境干净（见 3.4）；
- 在 `app.spec` 的 `excludes` 中增加用不到的包；
- 确认 `app.spec` 的 `excludes` 里 sklearn、scipy、pandas 都在（本项目运行时已不需要它们）。

参考：本项目实测 macOS 打包后 `.app` 为 **66 MB**、`.dmg` 为 **33 MB**，
主要体积来自 numpy 与 matplotlib，远低于 100 MB 上限。

---

## 五、目录结构

```
机器学习项目指南四/
├── README.md                 # 本文件（完整打包步骤）
├── 打包说明_macOS.md         # macOS 打包全流程（实际交付所用）
├── app/
│   ├── main.py               # 图形界面（tkinter）
│   ├── predictor.py          # 预测逻辑（与界面解耦，仅用标准库）
│   ├── model_numpy.py        # 纯 numpy 推理（无 sklearn/scipy）
│   └── resources/
│       ├── model_params.json     # 模型参数（JSON，4 KB）
│       ├── final_model.joblib    # 原始 sklearn 模型（仅供核对/重训）
│       ├── sample_input.csv      # 单点样例（3 条，含实测对照）
│       └── sample_batch.csv      # 批量样例（120 条，覆盖城乡梯度）
├── packaging/
│   ├── app.spec              # PyInstaller 配置（Windows）
│   ├── app_macos.spec        # PyInstaller 配置（macOS）
│   ├── verify_build.py       # 打包产物验证脚本（实机自检）
│   └── installer.iss         # Inno Setup 安装脚本
├── sample_data/              # 供用户直接使用的样例副本
└── docs/
    └── 用户手册.md            # 图文操作说明
```

## 六、样例文件位置

安装后样例文件位于安装目录下：

```
<安装目录>\resources\sample_input.csv     # 单点样例
<安装目录>\resources\sample_batch.csv     # 批量样例
```

软件内通过「载入样例文件」「载入内置样例」按钮可直接加载，无需手动找路径。

## 七、网络数据来源

「从 Open-Meteo 获取当日气象」使用公开 API，无需密钥：

- 气象：`https://archive-api.open-meteo.com/v1/archive`
- 空气质量：`https://air-quality-api.open-meteo.com/v1/air-quality`

坐标为南宁市中心（22.817°N, 108.366°E）。需联网，无网络时会给出明确提示。