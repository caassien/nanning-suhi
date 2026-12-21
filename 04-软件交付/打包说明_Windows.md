# Windows 打包说明

> **重要**：桌面上那个 `NanningSUHI-1.0.dmg` 是 **macOS 专用**的，Windows 打不开。
> `.app` / `.dmg` 是苹果的格式，跟 Windows 的 `.exe` 完全不通用。
> PyInstaller **不支持跨平台编译**——在 Mac 上打不出 Windows 的 exe，
> 必须在 Windows 机器上重新打一次。

本文给出三条路，按你的实际情况选。

---

## 路线对比

| 路线 | 需要什么 | 耗时 | 适合场景 |
|---|---|---|---|
| **A. GitHub 云端构建** | 只要浏览器 | 3 分钟 | **推荐**，不用碰任何 Windows 电脑 |
| **B. Windows 机器上打包** | 一台 Windows 电脑 | 10 分钟 | 离线 / 没网络时 |
| **C. 只交源码** | 无 | 1 分钟 | 老师只要求看代码 |

---

## 路线 A：GitHub 云端构建（推荐，最简单）

仓库里已配好 GitHub Actions 工作流，**用微软的 Windows 服务器替你打包**，
你只需要点几下鼠标，不用装 Python、不用开 Windows 电脑。

### 步骤

**第 1 步**：浏览器打开仓库

<https://github.com/caassien/nanning-suhi>

**第 2 步**：点顶部 **Actions** 标签

**第 3 步**：左侧选 **「构建 Windows 版本」**

**第 4 步**：右侧点 **Run workflow** → 绿色按钮确认

**第 5 步**：等 2–3 分钟，页面刷新，出现绿色 ✓

**第 6 步**：点进这次运行，拉到页面最底部 **Artifacts** 区域，下载

```
NanningSUHI-Windows.zip            ← 可执行程序（必需）
NanningSUHI-Windows-Setup.zip      ← 安装程序（如果有，加分项）
```

**第 7 步**：解压 `NanningSUHI-Windows.zip`，得到：

```
NanningSUHI\
├── NanningSUHI.exe      ← 双击运行
└── _internal\           ← 依赖库，不能删
```

拷到 U 盘带去机房即可，**机房电脑不需要装 Python**。

> ⚠️ **必须整个 `NanningSUHI` 文件夹一起拷**，只拷 exe 会启动失败。

### 这个工作流做了什么

工作流文件在 [.github/workflows/build-windows.yml](../.github/workflows/build-windows.yml)，
在 `windows-latest` 环境里依次执行：

1. 装 Python 3.11
2. 装 numpy / matplotlib / pyinstaller
3. **源码自检** —— 必须 `SELFTEST-PASS`
4. PyInstaller 打包
5. **打包产物自检** —— 验证的是 exe，不是源码
6. 上传 artifact
7. 顺便用 Inno Setup 做安装程序（可选，失败不影响 exe）

这两道自检的意义：如果源码有问题，第 3 步就停；如果打包漏了依赖，
第 5 步会抓到。本项目就曾在打包后才暴露 `No module named 'scipy'`
和图表中文变方块的问题——那时窗口照常能打开，肉眼根本看不出来。

---

---

## 路线 B：在 Windows 机器上打包

### 前提

- Windows 10 / 11
- 装 Python 3.9–3.12，**推荐 3.11**（兼容性最好）

### 步骤

**第 1 步：装 Python**

到 <https://www.python.org/downloads/> 下载 Python 3.11，安装时**务必勾选**：

```
☑ Add python.exe to PATH
```

装完打开命令提示符（Win+R 输入 `cmd`）验证：

```cmd
python --version
```

应输出 `Python 3.11.x`。

> 如果提示"不是内部或外部命令"，说明没勾 PATH。重新运行安装包，
> 选 "Modify" → 勾上 "Add Python to environment variables"。

**第 2 步：解压项目**

把 `刁礼财2415070130_课程设计.zip` 解压到任意位置，比如：

```
D:\课程设计\刁礼财2415070130_课程设计\
```

> 路径**不要有空格和特殊符号**，也不要放在桌面（桌面路径含中文用户名可能出问题）。

**第 3 步：打包**

进入 `04-软件交付\` 目录，**双击**：

```
packaging\build_windows.bat
```

脚本会自动完成 6 步，全程约 3–5 分钟（主要在下载依赖）。
你会在窗口里依次看到：

```
[1/5] Python 版本: Python 3.11.x
[2/5] 创建虚拟环境 .venv_win ...
[3/5] 安装依赖（用清华镜像，直连 PyPI 很慢）...
[4/5] 源码自检 ...
      [1] 模型加载成功  特征 33 个
      [2] 读取样例 sample_input.csv，3 行
      [3] 单点预测成功  21.93 °C  风险=中  裁剪=False
      [4] 批量预测成功  3 条
      [5] 特征贡献计算 ...
      [6] matplotlib 后端 TkAgg
      [7] matplotlib 中文字体 Microsoft YaHei
          中文渲染正常，无缺字警告
      SELFTEST-PASS
[5/5] 开始打包（约 1-3 分钟）...
验证打包产物 ...
      ✓ 打包产物验证通过：模型可加载、预测可执行
```

看到 **最后两行都打勾**，就成功了。

> **如果第 [4] 步就失败了**，说明源码本身有问题，打包出来的也一样，
> 脚本会停下来不继续。把报错截图发出来即可。

### 如果 bat 脚本出问题，手动执行等价命令

在 `04-软件交付\` 目录打开 cmd，逐条执行（每步都能看到输出，方便定位）：

```cmd
REM 1. 建虚拟环境
python -m venv .venv_win

REM 2. 激活（激活后命令行前面会出现 (.venv_win)）
.venv_win\Scripts\activate.bat

REM 3. 装依赖
pip install -i https://pypi.tuna.tsinghua.edu.cn/simple numpy matplotlib pyinstaller

REM 4. 源码自检 —— 必须看到 SELFTEST-PASS
python app\main.py --selftest

REM 5. 打包
pyinstaller packaging\app.spec --noconfirm

REM 6. 验证产物 —— 必须看到「验证通过」
python packaging\verify_build.py "dist\NanningSUHI\NanningSUHI.exe"
```

第 4 步和第 6 步是**两道闸门**：

- 第 4 步验证**源码**能不能跑
- 第 6 步验证**打包产物**能不能跑

两道都过了才算成功。之所以要分两次，是因为源码能跑不代表打包后能跑——
本项目就曾在打包后才暴露出 `No module named 'scipy'` 和图表中文变方块的问题，
而那时窗口照常能打开，看不出来。

**第 4 步：拿到程序**

```
04-软件交付\dist\NanningSUHI\
├── NanningSUHI.exe      ← 双击这个运行
├── resources\
│   ├── model_params.json
│   ├── sample_input.csv
│   └── sample_batch.csv
└── _internal\           ← 依赖库，不能删
```

> ⚠️ **必须整个 `NanningSUHI` 文件夹一起拷走**，不能只拷 `NanningSUHI.exe`。
> 这是 onedir 模式（作业要求不能打单文件），exe 依赖同目录的 `_internal`。

**第 5 步：验证**

双击 `NanningSUHI.exe`，窗口出现后直接点「开始评估」，应显示：

```
21.93 °C，热风险：中
```

切到「结果可视化」页，图表里的中文应正常显示（不是方块）。

---

## 制作安装程序（可选，加分项）

作业要求"配有安装程序"的话，用 Inno Setup：

**第 1 步**：下载安装 Inno Setup
<https://jrsoftware.org/isdl.php>（免费）

**第 2 步**：打开 `packaging\installer.iss`

**第 3 步**：菜单 Build → Compile（或按 F9）

**第 4 步**：产物在 `dist\NanningSUHI_Setup_v1.0.exe`

这个安装包满足作业的全部要求：

| 要求 | 实现 |
|---|---|
| 双击打开安装向导 | ✅ Inno Setup 标准向导 |
| 允许选择安装位置 | ✅ `DisableDirPage=no` |
| 允许创建桌面快捷方式 | ✅ `desktopicon` 任务，可选 |
| 安装包 < 100 MB | ✅ 预期 30–40 MB |

---

## 路线 C：只交源码

如果老师只要能看代码，不需要 exe，那交 zip 就行，里面有完整源码与文档。

老师（或任何人）拿到后在 Windows 上运行：

```cmd
cd 04-软件交付
pip install numpy matplotlib
cd app
python main.py
```

> **不需要装 sklearn / scipy / pandas**。模型已导出为 JSON 参数，
> 用纯 numpy 计算，与 sklearn 结果差值 < 1e-14。

---

## 常见问题

> **先看这条**：本项目是在 macOS 上开发的，Windows 打包脚本与
> spec 配置是按 Windows 惯例写的，**但没有在真实 Windows 机器上跑过**。
> 下面的命令都是标准流程，大概率一次通过；若某一步报错，
> 把 cmd 窗口里的完整输出发给老师/同学，排查起来很快。

| 现象 | 原因 | 解决 |
|---|---|---|
| `'python' 不是内部或外部命令` | 装 Python 时没勾 PATH | 重装 Python，勾选 "Add python.exe to PATH" |
| 双击 bat 一闪而过 | 脚本报错后窗口关闭 | 在 cmd 里手动运行 `packaging\build_windows.bat` 看报错 |
| 打包时提示找不到 tkinter | Python 安装时没装 tcl/tk | 重装 Python，确保勾选 "tcl/tk and IDLE" |
| 双击 exe 一闪而过 | GUI 程序无控制台，看不到错误 | 在 cmd 里运行 `dist\NanningSUHI\NanningSUHI.exe` 看报错 |
| 界面中文变方块 | 系统缺中文字体 | 极罕见；`pick_font()` 会自动回退到 SimHei/SimSun |
| **图表中文变方块** | matplotlib 字体没配 | 已由 `setup_matplotlib_fonts()` 处理；若仍异常，装「微软雅黑」字体 |
| 杀毒软件报警 | PyInstaller 产物常见误报 | 加入白名单；spec 里已关闭 UPX 压缩以降低误报 |
| 安装包超过 100 MB | 混进了 sklearn/scipy | 确认用 `packaging\app.spec`（已 exclude），别用别的 spec |

---

## 为什么必须在 Windows 上重新打包

PyInstaller 的工作方式是：把**当前操作系统**的 Python 解释器、依赖库、
以及平台相关的二进制文件（`.pyd` / `.dll` vs `.so` / `.dylib`）一起打包。

所以：

- 在 macOS 上打包 → 产出 `.app` / `.dmg`，只能在 Mac 跑
- 在 Windows 上打包 → 产出 `.exe`，只能在 Windows 跑
- **没有交叉编译**，官方文档明确说明不支持

这不是本项目的问题，是 PyInstaller 的设计。要同时支持两个平台，
只能在各自平台上各打一次包。

---

## 平台差异对照

| 维度 | macOS（已完成） | Windows（本文） |
|---|---|---|
| 打包配置 | `packaging/app_macos.spec` | `packaging/app.spec` |
| 产物格式 | `NanningSUHI.app` + `.dmg` | `NanningSUHI.exe` + `.exe` 安装包 |
| 安装方式 | 拖入「应用程序」 | 安装向导（Inno Setup） |
| 选安装位置 | 拖到任意文件夹 | ✅ 向导中可选 |
| 桌面快捷方式 | 手动拖 | ✅ 可选创建 |
| 体积 | 66 MB / 33 MB | 预期 30–40 MB |
| 一键脚本 | `packaging/build_macos.sh`（见 README） | `packaging/build_windows.bat` |