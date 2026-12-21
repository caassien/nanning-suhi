# macOS 打包说明

从源代码构建 `.app` 应用包与 `.dmg` 安装镜像的完整流程。

> **平台说明**：课程指南原文要求 Windows 的 `.exe` / `.msi`。本项目在 macOS 上完成开发与交付，对应产物为 `.app`（应用包）与 `.dmg`（磁盘映像安装程序）。功能要求（可选安装位置、可选创建快捷方式）通过 `.dmg` 的拖拽安装方式实现。Windows 打包流程见同目录下的 `README.md`，脚本已备好（`packaging/app.spec`、`packaging/installer.iss`）。

---

## 一、环境要求

| 项目 | 要求 |
|---|---|
| 操作系统 | macOS 11 或以上 |
| Python | **3.12（必须配 Tk 8.6+）** |
| Tk | **8.6 或 9.x，不可用 8.5** |
| 磁盘空间 | 约 1 GB（打包临时文件 + 产物） |

### ⚠️ 务必使用带新版 Tk 的 Python

这是本项目踩过的最深的坑，务必先看：

**症状**：程序能启动、进程在跑、没有任何报错，但窗口里一片空白，
什么控件都看不见。

**原因**：macOS 自带的 Command Line Tools Python（`/Library/Developer/
CommandLineTools/.../Python3.framework`）绑定的是 **Tk 8.5.9**，发布于
2018 年。这个版本在 macOS 15 之后有已知的渲染缺陷——控件树其实已经
完整建立（4 个标签页、18 个输入框都在），但一个都画不出来。

**验证方法**：跑一个最小窗口，看能否显示

```bash
python3 -c "import tkinter; print(tkinter.TkVersion)"
```

- 输出 `8.5` → 一定会空白，必须换
- 输出 `8.6` 或 `9.x` → 正常

**解决办法**：用 Homebrew 的 Python（自带新版 Tk）

```bash
brew install python@3.12 python-tk@3.12
/opt/homebrew/bin/python3.12 -c "import tkinter; print(tkinter.TkVersion)"
# 应输出 9.1（或 8.6 以上）
```

> Homebrew 的 `python@3.x` 默认不包含 tkinter，必须**另外装
> `python-tk@3.x`**，否则会报 `ModuleNotFoundError: No module named '_tkinter'`。

### 安装依赖

```bash
cd 04-软件交付

# 用 Homebrew 的 Python 建环境（不要用系统自带的 python3）
/opt/homebrew/bin/python3.12 -m venv .venv312
source .venv312/bin/activate

pip install -i https://pypi.tuna.tsinghua.edu.cn/simple \
    numpy matplotlib pyinstaller
```

> 直连 PyPI 实测极慢（20 秒仅下载 1.3 MB），务必用国内镜像。

验证：

```bash
pyinstaller --version      # 本项目验证于 6.22.3
```

---

## 二、构建 .app 应用包

作业要求**不能打包成单文件**，因此使用 `--onedir` 模式。配置文件 `packaging/app_macos.spec` 已写好。

```bash
cd 04-软件交付
pyinstaller packaging/app_macos.spec --noconfirm
```

### 产物位置

```
04-软件交付/
├── build/                          # 中间文件，可删除
└── dist/
    ├── NanningSUHI/                # onedir 目录
    │   ├── NanningSUHI             # 可执行文件
    │   ├── resources/              # 模型与样例
    │   │   ├── model_params.json
    │   │   ├── sample_input.csv
    │   │   └── sample_batch.csv
    │   └── _internal/              # Python 运行时与依赖
    └── NanningSUHI.app             # ← 可双击运行的应用包
```

### 验证启动

**方式一：命令行**（可看到错误输出）

```bash
./dist/NanningSUHI/NanningSUHI
```

**方式二：双击**

在 Finder 中双击 `dist/NanningSUHI.app`。

> 首次打开可能提示"无法验证开发者"。解决：右键点击 → 打开 → 在弹窗中再点"打开"。
> 或在终端执行 `xattr -cr dist/NanningSUHI.app` 清除隔离属性。

### 验证要点

启动后应看到主窗口，四个标签页。**直接点"开始评估"应显示约 21.9 °C / 中风险**——若显示 50 °C 左右或报错，说明模型资源未正确打包。

### 自动化验证（推荐）

光看窗口能不能打开是不够的 —— 必须验证**打包后的程序真的能算出预测值**。
项目提供了验证脚本：

```bash
python packaging/verify_build.py "dist/NanningSUHI.app/Contents/MacOS/NanningSUHI"
```

它以上子进程方式带 `--selftest` 参数启动打包好的程序（不创建窗口），
依次检查「模型加载 → 读取样例 → 单点预测 → 批量预测 → 特征贡献 → 图表后端」，
全部通过时输出：

```
[1] 模型加载成功  特征 33 个
[2] 读取样例 sample_input.csv，3 行
[3] 单点预测成功  21.93 °C  风险=中  裁剪=False
[4] 批量预测成功  3 条
[5] 特征贡献计算 ...
    截距 25.45，Top1 temperature_2m_mean
[6] matplotlib 后端 TkAgg
SELFTEST-PASS
✓ 打包产物验证通过：模型可加载、预测可执行
```

> 这个脚本的价值在于：它验证的是 `dist/` 里的**打包产物**，而不是源码。
> 源码能跑不代表打包后能跑 —— 缺一个 hiddenimport 就会在用户机器上炸，
> 而窗口照常能打开。实测本项目的打包就曾在第 [6] 步报 `No module named 'PIL'`。

---

## 三、制作 .dmg 安装镜像

macOS 的安装程序标准形式是磁盘映像（`.dmg`）。用户打开后，将应用拖入「应用程序」文件夹即完成安装。

### 3.1 准备安装背景图（可选）

如需自定义背景，放一张 `packaging/dmg_background.png`（建议 600×400）。没有也可正常生成。

### 3.2 用 create-dmg 打包（推荐）

```bash
# 安装 create-dmg
brew install create-dmg

cd 04-软件交付

create-dmg \
  --volname "南宁地表热环境评估" \
  --window-pos 200 120 \
  --window-size 620 400 \
  --icon-size 100 \
  --icon "NanningSUHI.app" 150 190 \
  --app-drop-link 450 190 \
  --no-internet-enable \
  "dist/NanningSUHI-1.0.dmg" \
  "dist/NanningSUHI.app"
```

产物：`dist/NanningSUHI-1.0.dmg`

**参数说明**：

| 参数 | 作用 |
|---|---|
| `--volname` | 打开 dmg 后显示的磁盘名称 |
| `--icon "NanningSUHI.app" 150 190` | 应用图标位置 |
| `--app-drop-link 450 190` | 「拖到这里安装」的 Applications 链接位置 |

### 3.3 备用方案：用系统自带 hdiutil（无需装 create-dmg）

如果 `brew install create-dmg` 不成功，用系统自带工具也能做出满足要求的 dmg：

```bash
cd 04-软件交付

# 建一个临时目录，放入应用和 Applications 快捷方式
rm -rf /tmp/dmg_stage
mkdir -p /tmp/dmg_stage
cp -R dist/NanningSUHI.app /tmp/dmg_stage/
ln -s /Applications /tmp/dmg_stage/Applications

# 生成 dmg
hdiutil create -volname "南宁地表热环境评估" \
  -srcfolder /tmp/dmg_stage \
  -ov -format UDZO \
  "dist/NanningSUHI-1.0.dmg"
```

`-format UDZO` 表示压缩格式，可有效控制体积。

产物同样在 `dist/NanningSUHI-1.0.dmg`。

### 3.4 验证 dmg

```bash
# 挂载查看
open NanningSUHI-1.0.dmg
```

应看到窗口中有应用图标和「应用程序」文件夹链接。把应用拖进去，再从「启动台」启动验证。

卸载：

```bash
hdiutil detach "/Volumes/南宁地表热环境评估"
```

---

## 四、对照作业要求的实现情况

| 作业要求 | macOS 下的实现 | 说明 |
|---|---|---|
| 不能打包成单文件 | ✅ onedir 模式 | `app_macos.spec` 中 `COLLECT` 产出目录而非单文件 |
| 双击打开安装向导 | ⚠️ 改为拖拽安装 | `.dmg` 是 macOS 标准安装方式，无"向导"概念 |
| 允许选择安装位置 | ✅ | 用户可将 .app 拖到任意文件夹；拖到「应用程序」为默认推荐 |
| 允许创建桌面快捷方式 | ✅ | 用户可从「应用程序」把图标拖到桌面，或用「启动台」 |
| 安装包小于 100 MB | ✅ **33 MB**（.dmg）/ 66 MB（.app） | 见第五、体积控制 |
| 配有打包说明 | ✅ 本文件 | |

> **平台差异说明**：macOS 的 `.dmg` 安装方式与 Windows 的 `.msi` 向导理念不同——macOS 生态惯例是"拖拽安装"，系统不提供安装路径选择对话框。本项目的 `.dmg` 已放入 `Applications` 符号链接，用户拖入即安装到系统应用目录，也可拖到其他位置。Windows 版本的可选路径与快捷方式向导实现见 `packaging/installer.iss`。

---

## 五、体积控制

查看产物大小：

```bash
du -sh dist/NanningSUHI.app
ls -lh dist/NanningSUHI-1.0.dmg
```

要求安装程序 **< 100 MB**。若超出：

1. **在干净的虚拟环境中打包**（推荐做法）。不要用装了 Anaconda 或其他大包的环境，否则会把无关库一起打进去。
2. **确认 `excludes` 生效**：`app_macos.spec` 已排除 **sklearn、scipy、pandas、joblib**、PyQt、jupyter、pytest 等。本软件运行时只需 numpy + matplotlib，模型以 JSON 参数形式由 `model_numpy.py` 计算，因此不必带上整个数据科学栈。
3. **删除中间文件**：`build/` 目录可删，不影响产物。
4. **dmg 用压缩格式**：`-format UDZO`。

参考体积：本项目实测 `.app` 为 **66 MB**、`.dmg` 为 **33 MB**，主要体积来自 numpy 与 matplotlib。
如果打出来超过 100 MB，基本可以断定 sklearn/scipy 又被带进去了——检查 spec 的 `excludes`，
并确认代码里没有任何 `import sklearn` / `import pandas` / `import scipy`。

---

## 六、常见问题

| 现象 | 原因 | 解决 |
|---|---|---|
| 启动报"找不到模型文件" | `resources/` 未打入 | 检查 `dist/NanningSUHI/resources/model_params.json` 是否存在；确认 spec 的 `datas` 三项都在 |
| 双击无反应 | 无控制台看不到错误 | 用命令行 `./dist/NanningSUHI/NanningSUHI` 运行看输出 |
| **窗口打开但一片空白** | **Tk 8.5 在新 macOS 的渲染缺陷** | 装 `python-tk@3.12`，用 Homebrew Python 3.12 重建。详见第一节 |
| 界面文字是方块 | 字体写死为 Windows 字体 | `pick_font()` 会按平台回退到 PingFang SC；若仍异常，检查 `tkfont.families()` |
| **图表里中文是方块**（界面正常） | **matplotlib 有独立的字体配置** | `setup_matplotlib_fonts()` 已处理；它与 tkinter 是两套配置，改界面字体不会影响图表 |
| 提示"无法验证开发者" | macOS Gatekeeper | 右键 → 打开；或 `xattr -cr dist/NanningSUHI.app` |
| 报 `ModuleNotFoundError: PIL` | 误把 PIL 排除了 | `matplotlib.colors` 导入时硬依赖 PIL，必须从 `excludes` 中移除 `PIL` |
| 报 `ModuleNotFoundError: sklearn` | 旧版代码残留 | 现在不该出现；检查是否有文件还在 `import sklearn` |
| Tk 相关报错 | 系统 Python 的 Tk 版本差异 | 用 Homebrew 的 python3 建虚拟环境，其 Tk 更完整 |
| 打包体积过大 | 环境不干净 | 用全新 venv 只装必要依赖 |

---

## 七、完整命令汇总

```bash
# 1. 建环境
cd 04-软件交付
python3 -m venv venv_build && source venv_build/bin/activate
pip install -i https://pypi.tuna.tsinghua.edu.cn/simple \
    numpy matplotlib pyinstaller

# 2. 构建 .app
pyinstaller packaging/app_macos.spec --noconfirm

# 3. 验证
./dist/NanningSUHI/NanningSUHI

# 4. 制作 dmg（二选一）
brew install create-dmg && create-dmg \
  --volname "南宁地表热环境评估" \
  --icon "NanningSUHI.app" 150 190 \
  --app-drop-link 450 190 \
  --no-internet-enable \
  "dist/NanningSUHI-1.0.dmg" "dist/NanningSUHI.app"

# 或
rm -rf /tmp/dmg_stage && mkdir -p /tmp/dmg_stage
cp -R dist/NanningSUHI.app /tmp/dmg_stage/ && ln -s /Applications /tmp/dmg_stage/Applications
hdiutil create -volname "南宁地表热环境评估" -srcfolder /tmp/dmg_stage \
  -ov -format UDZO "dist/NanningSUHI-1.0.dmg"

# 5. 检查体积
ls -lh dist/NanningSUHI-1.0.dmg
```