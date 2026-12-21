"""南宁城市地表热环境评估系统 —— 桌面应用主程序。

框架：tkinter（Python 标准库，跨平台，打包体积小）
运行：python main.py
"""
from __future__ import annotations

import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))

try:
    import matplotlib
    matplotlib.use("TkAgg")
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure
    HAS_MPL = True
except Exception:  # noqa: BLE001
    HAS_MPL = False


FONT_CANDIDATES = (
    # Windows
    "Microsoft YaHei",     # 微软雅黑，Win7 以后自带
    "SimHei",              # 黑体，老系统与部分精简版才有
    "SimSun",              # 宋体，兜底
    # macOS
    "PingFang SC",         # 苹方，简体中文首选
    "Hiragino Sans GB",    # 冬青黑体
    "Heiti SC",
    # Linux / 通用
    "Noto Sans CJK SC",
    "WenQuanYi Micro Hei",
    "Arial Unicode MS",
)


def setup_matplotlib_fonts():
    """让 matplotlib 能显示中文。

    matplotlib 有自己独立的字体配置，跟 tkinter 完全是两套。
    不配置的话，图表里的中文会全变成方块（豆腐块），而且不报错。
    这里按平台挑第一个系统上真实存在的字体，最后把 sans-serif
    列表整体换成它——比只设 font.family 更可靠，能覆盖到各个组件。
    """
    if not HAS_MPL:
        return None
    from matplotlib import font_manager, rcParams

    available = {f.name for f in font_manager.fontManager.ttflist}
    for name in FONT_CANDIDATES:
        if name in available:
            rcParams["font.sans-serif"] = [name, "DejaVu Sans"]
            # 负数负号用 ASCII 连字符，否则中文下可能显示成方块
            rcParams["axes.unicode_minus"] = False
            return name
    rcParams["axes.unicode_minus"] = False
    return None

import predictor as P

APP_TITLE = "南宁城市地表热环境评估系统"
APP_VERSION = "1.0"

# 输入字段分组：(显示名, 字段名, 默认值)
# 默认值取自数据集中的真实格点（南宁郊区、2024-12-24 晴天），
# 保证用户打开软件直接点"开始评估"就能得到合理结果（约 21 °C）。
# 若用臆造值，多特征同时偏离训练分布会导致预测异常。
FIELD_GROUPS = [
    ("地表覆盖（比例 0-1）", [
        ("建成区占比", "lc_built_frac", 0.20),
        ("林地占比", "lc_tree_frac", 0.57),
        ("耕地占比", "lc_crop_frac", 0.20),
        ("水体占比", "lc_water_frac", 0.001),
        ("草地占比", "lc_grass_frac", 0.015),
        ("裸地占比", "lc_bare_frac", 0.007),
        ("灌木占比", "lc_shrub_frac", 0.0),
        ("湿地占比", "lc_wetland_frac", 0.0),
    ]),
    ("地形", [
        ("平均高程(m)", "elev_mean", 81.5),
        ("平均坡度(°)", "slope_mean", 4.3),
        ("地形起伏(m)", "relief_m", 28.0),
    ]),
    ("气象条件", [
        ("日最高气温(°C)", "temperature_2m_max", 18.6),
        ("日最低气温(°C)", "temperature_2m_min", 8.5),
        ("日均气温(°C)", "temperature_2m_mean", 13.1),
        ("最大风速(m/s)", "wind_speed_10m_max", 15.7),
        ("平均云量(%)", "cloud_cover_mean", 83.0),
        ("日降水(mm)", "precipitation_sum", 0.0),
    ]),
]

REQUIRED_COLUMNS = ["date"] + [f for _, fs in FIELD_GROUPS for _, f, _ in fs]


def pick_font(*candidates):
    """挑一个系统上真实存在的中文字体。

    「Microsoft YaHei」是 Windows 字体，macOS 上并不存在。
    Tk 找不到字体时不会报错，而是静默退化成方块或空白——这类问题
    在 Windows 开发机上完全看不出来，必须按平台探测。
    注意：必须在 Tk 根窗口创建之后调用，否则拿不到字体列表。
    """
    try:
        import tkinter.font as tkfont
        available = set(tkfont.families())
    except Exception:  # noqa: BLE001
        return candidates[0]
    for name in candidates:
        if name in available:
            return name
    return candidates[-1]


# 创建 Tk 根窗口后填充，见 App.__init__
FONT_UI = "TkDefaultFont"
FONT_MONO = "Courier"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        # 根窗口建好之后才能枚举系统字体
        global FONT_UI, FONT_MONO
        FONT_UI = pick_font(*FONT_CANDIDATES)
        FONT_MONO = pick_font("Consolas", "Menlo", "Monaco", "Courier New")
        # matplotlib 的字体是另一套配置，必须单独设，否则图表中文变方块
        self.mpl_font = setup_matplotlib_fonts()
        self.title(f"{APP_TITLE}  v{APP_VERSION}")
        self.geometry("1180x760")
        self.minsize(980, 680)

        self.bundle = None
        self.entries: dict[str, tk.StringVar] = {}
        self.batch_rows = None   # 批量预测结果（list[dict]）
        self.last_result = None

        self._build_style()
        self._load_model()
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    # ------------------------------------------------------------------
    def _build_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Title.TLabel", font=(FONT_UI, 15, "bold"))
        style.configure("Sub.TLabel", foreground="#555")
        style.configure("Head.TLabelframe.Label",
                        font=(FONT_UI, 10, "bold"))
        style.configure("Big.TLabel", font=(FONT_UI, 22, "bold"))
        style.configure("Treeview", rowheight=24)

    def _load_model(self):
        try:
            self.bundle = P.load_model()
        except P.ModelError as exc:
            messagebox.showerror("模型加载失败", str(exc))
            self.destroy()
            raise SystemExit(1)

    # ------------------------------------------------------------------
    def _build_ui(self):
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=8, pady=8)

        self.tab_predict = ttk.Frame(nb)
        self.tab_batch = ttk.Frame(nb)
        self.tab_chart = ttk.Frame(nb)
        self.tab_about = ttk.Frame(nb)
        nb.add(self.tab_predict, text="  单点评估  ")
        nb.add(self.tab_batch, text="  批量导入  ")
        nb.add(self.tab_chart, text="  结果可视化  ")
        nb.add(self.tab_about, text="  关于  ")
        self.notebook = nb

        self._build_predict_tab()
        self._build_batch_tab()
        self._build_chart_tab()
        self._build_about_tab()
        self._build_statusbar()

    # ==================================================================
    # 单点评估
    # ==================================================================
    def _build_predict_tab(self):
        outer = ttk.Frame(self.tab_predict)
        outer.pack(fill="both", expand=True, padx=6, pady=6)

        left = ttk.Frame(outer)
        left.pack(side="left", fill="both", expand=True)

        right = ttk.Frame(outer, width=360)
        right.pack(side="right", fill="y", padx=(10, 0))
        right.pack_propagate(False)

        # --- 输入区（可滚动）---
        canvas = tk.Canvas(left, highlightthickness=0)
        sb = ttk.Scrollbar(left, orient="vertical", command=canvas.yview)
        form = ttk.Frame(canvas)
        form.bind("<Configure>",
                  lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=form, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        # 日期行
        top = ttk.LabelFrame(form, text="观测日期", style="Head.TLabelframe")
        top.pack(fill="x", padx=6, pady=6)
        self.entries["date"] = tk.StringVar(value="2024-12-24")
        ttk.Label(top, text="日期 (YYYY-MM-DD)：").pack(side="left", padx=6, pady=6)
        ttk.Entry(top, textvariable=self.entries["date"], width=16).pack(
            side="left", pady=6)
        ttk.Button(top, text="从 Open-Meteo 获取当日气象",
                   command=self.on_fetch_online).pack(side="left", padx=10)

        for title, fields in FIELD_GROUPS:
            box = ttk.LabelFrame(form, text=title, style="Head.TLabelframe")
            box.pack(fill="x", padx=6, pady=6)
            for i, (label, name, default) in enumerate(fields):
                r, c = divmod(i, 3)
                ttk.Label(box, text=label).grid(
                    row=r, column=c * 2, sticky="e", padx=(8, 4), pady=4)
                var = tk.StringVar(value=str(default))
                self.entries[name] = var
                ttk.Entry(box, textvariable=var, width=12).grid(
                    row=r, column=c * 2 + 1, sticky="w", padx=(0, 12), pady=4)

        btns = ttk.Frame(form)
        btns.pack(fill="x", padx=6, pady=12)
        ttk.Button(btns, text="开始评估", command=self.on_predict).pack(
            side="left", padx=4)
        ttk.Button(btns, text="重置为示例值", command=self.on_reset).pack(
            side="left", padx=4)
        ttk.Button(btns, text="载入样例文件", command=self.on_load_sample).pack(
            side="left", padx=4)

        # --- 结果区 ---
        res = ttk.LabelFrame(right, text="评估结果", style="Head.TLabelframe")
        res.pack(fill="both", expand=True, pady=(0, 8))

        self.lbl_pred = ttk.Label(res, text="--", style="Big.TLabel")
        self.lbl_pred.pack(pady=(18, 2))
        ttk.Label(res, text="预测地表温度 (°C)", style="Sub.TLabel").pack()

        self.lbl_risk = tk.Label(res, text="等待评估", font=(FONT_UI, 13, "bold"),
                                 fg="#666")
        self.lbl_risk.pack(pady=12)

        self.lbl_desc = ttk.Label(res, text="", wraplength=320, justify="left")
        self.lbl_desc.pack(padx=12, pady=4)

        ttk.Separator(res).pack(fill="x", padx=12, pady=10)

        ttk.Label(res, text="特征贡献 Top5（可解释性）",
                  style="Sub.TLabel").pack(anchor="w", padx=12)
        self.txt_contrib = tk.Text(res, height=7, width=42, font=("Consolas", 9),
                                   state="disabled", relief="flat",
                                   background="#f7f9fb")
        self.txt_contrib.pack(padx=12, pady=6, fill="x")

        self.lbl_missing = ttk.Label(res, text="", wraplength=320,
                                     foreground="#b26a00", justify="left")
        self.lbl_missing.pack(padx=12, pady=6, anchor="w")

    def on_reset(self):
        for _, fields in FIELD_GROUPS:
            for _, name, default in fields:
                self.entries[name].set(str(default))
        self.entries["date"].set("2024-12-24")
        self.lbl_pred.config(text="--")
        self.lbl_risk.config(text="等待评估", fg="#666")
        self.lbl_desc.config(text="")
        self.lbl_missing.config(text="")
        self._set_text(self.txt_contrib, "")

    def collect_input(self) -> dict:
        rec = {"date": self.entries["date"].get().strip()}
        bad = []
        for _, fields in FIELD_GROUPS:
            for label, name, _ in fields:
                raw = self.entries[name].get().strip()
                if raw == "":
                    bad.append(f"{label} 未填写")
                    continue
                try:
                    rec[name] = float(raw)
                except ValueError:
                    bad.append(f"{label} 不是有效数字：{raw}")
        if bad:
            raise ValueError("请修正以下输入：\n\n" + "\n".join(bad))
        d = rec["date"]
        try:
            datetime.strptime(d, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError(
                f"日期格式错误：{d}\n应为 YYYY-MM-DD，例如 2024-12-24") from exc
        return rec

    def on_predict(self):
        try:
            rec = self.collect_input()
        except ValueError as exc:
            messagebox.showwarning("输入有误", str(exc))
            return
        try:
            r = P.predict_one(self.bundle, rec)
        except P.ModelError as exc:
            messagebox.showerror("评估失败", str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("未预期的错误",
                                 f"{type(exc).__name__}: {exc}\n\n"
                                 + traceback.format_exc()[-800:])
            return

        self.last_result = {"record": rec, **r}
        self.lbl_pred.config(text=f"{r['lst_pred']:.1f}")
        self.lbl_risk.config(text=f"热风险等级：{r['risk_level']}",
                             fg=r["risk_color"])
        self.lbl_desc.config(text=r["risk_desc"])

        # 特征贡献
        try:
            contrib, intercept = P.feature_contributions(self.bundle, rec)
            lines = [f"（模型截距 {intercept:.2f}）"]
            for k, v in contrib.items():
                lab = P.FEATURE_LABELS.get(k, k)
                sign = "+" if v >= 0 else ""
                lines.append(f"{lab:<14}{sign}{v:7.3f}")
            self._set_text(self.txt_contrib, "\n".join(lines))
        except Exception:  # noqa: BLE001
            self._set_text(self.txt_contrib, "（当前模型不支持贡献分析）")

        notes = []
        if r.get("clipped"):
            notes.append(f"⚠ 模型原始输出 {r['raw_pred']:.1f} °C 超出训练范围，"
                         f"已裁剪到 {r['lst_pred']:.1f} °C")
        for w in r.get("warnings", []):
            notes.append("⚠ " + w)
        miss = r["missing_features"]
        if miss:
            shown = [P.FEATURE_LABELS.get(m, m) for m in miss[:4]]
            more = f" 等 {len(miss)} 项" if len(miss) > 4 else ""
            notes.append(f"提示：以下输入未提供，已按训练中位数填补："
                         f"{', '.join(shown)}{more}")
        self.lbl_missing.config(text="\n".join(notes) if notes else "")
        self._status(f"评估完成：预测 {r['lst_pred']:.2f} °C，"
                     f"热风险 {r['risk_level']}")

    def on_fetch_online(self):
        try:
            rec = self.collect_input()
        except ValueError:
            d = self.entries["date"].get().strip()
            if not d:
                messagebox.showwarning("提示", "请先填写日期")
                return
            rec = {"date": d}

        lat, lon = 22.817, 108.366  # 南宁市中心
        self._status("正在从 Open-Meteo 获取气象数据 ...")
        self.update_idletasks()
        try:
            w = P.fetch_weather(lat, lon, rec["date"])
            a = P.fetch_air_quality(lat, lon, rec["date"])
        except P.ModelError as exc:
            messagebox.showerror("获取失败", str(exc))
            self._status("获取失败")
            return

        mapping = {
            "temperature_2m_max": "temperature_2m_max",
            "temperature_2m_min": "temperature_2m_min",
            "temperature_2m_mean": "temperature_2m_mean",
            "wind_speed_10m_max": "wind_speed_10m_max",
            "cloud_cover_mean": "cloud_cover_mean",
            "precipitation_sum": "precipitation_sum",
        }
        filled = 0
        for src, dst in mapping.items():
            v = w.get(src)
            if v is not None and dst in self.entries:
                self.entries[dst].set(f"{v}")
                filled += 1
        msg = f"已从网络填入 {filled} 项气象数据"
        if a:
            msg += "，并获取到空气质量数据"
        self._status(msg)
        messagebox.showinfo("获取成功", msg + "。\n\n"
                            "地表覆盖与地形仍需手动填写（遥感数据需专业处理）。")

    def on_load_sample(self):
        p = APP_DIR / "resources" / "sample_input.csv"
        if not p.exists():
            messagebox.showwarning("找不到样例", f"样例文件不存在：\n{p}")
            return
        self.load_csv_to_form(p)

    def load_csv_to_form(self, path: Path):
        try:
            _, rows = P.read_csv(path)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("读取失败", f"无法读取 CSV：{exc}")
            return
        if not rows:
            messagebox.showwarning("文件为空", "CSV 中没有数据行")
            return
        row = P.coerce_row(rows[0])
        for _, fields in FIELD_GROUPS:
            for _, name, _ in fields:
                v = row.get(name)
                if v is not None:
                    self.entries[name].set(f"{v}")
        if row.get("date") is not None:
            self.entries["date"].set(str(row["date"]))
        self._status(f"已载入样例第一条记录（共 {len(rows)} 条）：{path.name}")
        if len(rows) > 1:
            messagebox.showinfo(
                "已载入",
                f"样例含 {len(rows)} 条记录，已载入第 1 条到表单。\n"
                "如需预测全部记录，请到「批量导入」页导入该文件。")

    # ==================================================================
    # 批量导入
    # ==================================================================
    def _build_batch_tab(self):
        top = ttk.Frame(self.tab_batch)
        top.pack(fill="x", padx=8, pady=8)
        ttk.Button(top, text="导入 CSV 文件",
                   command=self.on_import_csv).pack(side="left", padx=4)
        ttk.Button(top, text="载入内置样例",
                   command=self.on_load_batch_sample).pack(side="left", padx=4)
        ttk.Button(top, text="导出预测结果",
                   command=self.on_export).pack(side="left", padx=4)
        self.lbl_batch = ttk.Label(top, text="尚未导入数据", style="Sub.TLabel")
        self.lbl_batch.pack(side="left", padx=16)

        cols = ("grid_id", "date", "lc_built_frac", "temperature_2m_mean",
                "预测LST_C", "热风险")
        heads = ("格点", "日期", "建成区占比", "日均气温", "预测LST(°C)", "热风险")
        wrap = ttk.Frame(self.tab_batch)
        wrap.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", height=18)
        for c, h in zip(cols, heads):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=140, anchor="center")
        vs = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vs.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")

    def validate_csv(self, fields: list[str], rows: list[dict]) -> list[str]:
        """检查列是否齐全、类型是否可用。返回问题列表。"""
        problems = []
        have = set(fields or [])
        missing = [c for c in REQUIRED_COLUMNS if c not in have]
        if missing:
            problems.append("缺少必要列：" + ", ".join(missing[:8])
                            + (" 等" if len(missing) > 8 else ""))
        if "date" in have:
            bad = 0
            for r in rows:
                v = (r.get("date") or "").strip()
                if not v:
                    continue
                try:
                    datetime.strptime(v, "%Y-%m-%d")
                except ValueError:
                    bad += 1
            if bad:
                problems.append(f"date 列有 {bad} 行日期格式不是 YYYY-MM-DD")
        numeric_issues = []
        for c in REQUIRED_COLUMNS:
            if c == "date" or c not in have:
                continue
            n_bad = 0
            for r in rows:
                v = r.get(c)
                if v is None or v == "":
                    continue
                try:
                    float(v)
                except (TypeError, ValueError):
                    n_bad += 1
            if n_bad > 0:
                numeric_issues.append(f"{c}({n_bad} 行)")
        if numeric_issues:
            problems.append("以下列存在非数值内容：" + ", ".join(numeric_issues[:6]))
        return problems

    def on_import_csv(self):
        path = filedialog.askopenfilename(
            title="选择数据文件",
            filetypes=[("CSV 文件", "*.csv"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            fields, rows = P.read_csv(path)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("读取失败", f"无法解析该文件：\n{exc}")
            return

        if not rows:
            messagebox.showwarning("文件为空", "CSV 中没有数据行")
            return

        problems = self.validate_csv(fields, rows)
        if problems:
            messagebox.showerror(
                "数据格式有误",
                "文件存在以下问题，请修正后重试：\n\n• " + "\n• ".join(problems))
            return

        try:
            out = self._run_batch(rows)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("批量预测失败",
                                 f"{type(exc).__name__}: {exc}")
            return

        self.batch_rows = out
        self._fill_tree(out)
        self.lbl_batch.config(text=f"已导入 {len(out)} 条记录：{Path(path).name}")
        self._status(f"批量预测完成，共 {len(out)} 条")
        self._refresh_chart()

    def _run_batch(self, rows: list[dict]) -> list[dict]:
        """对原始行做数值转换 + 预测，并把原始列与预测列合并。"""
        recs = [P.coerce_row(r) for r in rows]
        preds = P.predict_rows(self.bundle, recs)
        out = []
        for rec, pred in zip(recs, preds):
            merged = dict(rec)
            merged.update(pred)
            out.append(merged)
        return out

    def on_load_batch_sample(self):
        p = APP_DIR / "resources" / "sample_batch.csv"
        if not p.exists():
            messagebox.showwarning("找不到样例", f"样例文件不存在：\n{p}")
            return
        try:
            _, rows = P.read_csv(p)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("读取失败", str(exc))
            return
        out = self._run_batch(rows)
        self.batch_rows = out
        self._fill_tree(out)
        self.lbl_batch.config(text=f"已载入内置样例 {len(out)} 条")
        self._status(f"批量预测完成，共 {len(out)} 条")
        self._refresh_chart()

    def _fill_tree(self, rows: list[dict]):
        for item in self.tree.get_children():
            self.tree.delete(item)
        for r in rows[:500]:
            built = r.get("lc_built_frac")
            tmean = r.get("temperature_2m_mean")
            self.tree.insert("", "end", values=(
                r.get("grid_id") or "-",
                r.get("date") or "-",
                f"{built:.2f}" if isinstance(built, (int, float)) else "-",
                f"{tmean:.1f}" if isinstance(tmean, (int, float)) else "-",
                f"{r['预测LST_C']:.2f}",
                r["热风险"],
            ))
        if len(rows) > 500:
            self._status(f"表格仅显示前 500 条，导出可得到全部 {len(rows)} 条")

    def on_export(self):
        if self.batch_rows is None:
            messagebox.showinfo("提示", "请先导入并完成批量预测")
            return
        path = filedialog.asksaveasfilename(
            title="保存预测结果", defaultextension=".csv",
            filetypes=[("CSV 文件", "*.csv")],
            initialfile="预测结果.csv")
        if not path:
            return
        try:
            fieldnames = list(self.batch_rows[0].keys())
            P.write_csv(path, fieldnames, self.batch_rows)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("保存失败", str(exc))
            return
        self._status(f"已保存到 {path}")
        messagebox.showinfo("导出成功", f"预测结果已保存：\n{path}")

    # ==================================================================
    # 可视化
    # ==================================================================
    def _build_chart_tab(self):
        if not HAS_MPL:
            ttk.Label(self.tab_chart,
                      text="未安装 matplotlib，无法显示图表。\n\n"
                           "请执行：pip install matplotlib").pack(pady=40)
            return
        bar = ttk.Frame(self.tab_chart)
        bar.pack(fill="x", padx=8, pady=8)
        ttk.Label(bar, text="图表类型：").pack(side="left")
        self.chart_var = tk.StringVar(value="热风险分布")
        cb = ttk.Combobox(bar, textvariable=self.chart_var, width=24,
                          state="readonly",
                          values=["热风险分布", "建成度与预测温度",
                                  "各格点预测温度排序", "单点特征贡献"])
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self._refresh_chart())
        ttk.Button(bar, text="刷新", command=self._refresh_chart).pack(
            side="left", padx=6)
        self.lbl_chart_hint = ttk.Label(
            bar, text="（批量数据或单点评估结果均可作图）", style="Sub.TLabel")
        self.lbl_chart_hint.pack(side="left", padx=10)

        self.chart_holder = ttk.Frame(self.tab_chart)
        self.chart_holder.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.canvas_widget = None

    def _refresh_chart(self):
        if not HAS_MPL:
            return
        kind = self.chart_var.get()
        fig = Figure(figsize=(8.2, 5.0), dpi=100)
        ax = fig.add_subplot(111)

        rows = self.batch_rows
        if kind == "单点特征贡献":
            self._chart_contrib(fig, ax)
        elif not rows:
            ax.text(0.5, 0.5, "请先在「批量导入」页导入数据\n或进行单点评估",
                    ha="center", va="center", fontsize=12, color="#888")
            ax.set_axis_off()
        elif kind == "热风险分布":
            counts = {}
            for r in rows:
                counts[r["热风险"]] = counts.get(r["热风险"], 0) + 1
            names, colors, vals = [], [], []
            for _, name, color, _ in P.RISK_LEVELS:
                if name in counts:
                    names.append(name)
                    colors.append(color)
                    vals.append(counts[name])
            bars = ax.bar(names, vals, color=colors, edgecolor="white")
            for b, v in zip(bars, vals):
                ax.text(b.get_x() + b.get_width() / 2, v, str(v),
                        ha="center", va="bottom", fontsize=10)
            ax.set_xlabel("热风险等级")
            ax.set_ylabel("格点数量（个）")
            ax.set_title(f"各热风险等级的格点分布（共 {len(rows)} 个格点）")
            ax.grid(axis="y", alpha=0.3)
        elif kind == "建成度与预测温度":
            xs, ys = [], []
            for r in rows:
                v = r.get("lc_built_frac")
                if isinstance(v, (int, float)):
                    xs.append(v)
                    ys.append(r["预测LST_C"])
            ax.scatter(xs, ys, s=26, alpha=0.65, color="#2c7fb8",
                       edgecolors="white", linewidths=0.4)
            ax.set_xlabel("建成区占比（0-1，1 表示全为建成区）")
            ax.set_ylabel("预测地表温度 (°C)")
            ax.set_title("建成区占比与预测地表温度的关系")
            ax.grid(alpha=0.3)
        elif kind == "各格点预测温度排序":
            vals = sorted((r["预测LST_C"] for r in rows), reverse=True)
            mean = sum(vals) / len(vals) if vals else 0
            ax.plot(range(len(vals)), vals, color="#c0392b", lw=1.4)
            ax.axhline(mean, color="#555", ls="--", lw=1,
                       label=f"平均 {mean:.1f} °C")
            ax.set_xlabel("格点排序（按预测温度从高到低）")
            ax.set_ylabel("预测地表温度 (°C)")
            ax.set_title("格点预测温度排序曲线")
            ax.legend()
            ax.grid(alpha=0.3)

        fig.tight_layout()
        if self.canvas_widget is not None:
            self.canvas_widget.get_tk_widget().destroy()
        self.canvas_widget = FigureCanvasTkAgg(fig, master=self.chart_holder)
        self.canvas_widget.draw()
        self.canvas_widget.get_tk_widget().pack(fill="both", expand=True)

    def _chart_contrib(self, fig, ax):
        if not self.last_result:
            ax.text(0.5, 0.5, "请先在「单点评估」页完成一次评估",
                    ha="center", va="center", fontsize=12, color="#888")
            ax.set_axis_off()
            return
        try:
            contrib, _ = P.feature_contributions(
                self.bundle, self.last_result["record"])
        except Exception:  # noqa: BLE001
            ax.text(0.5, 0.5, "当前模型不支持特征贡献分析",
                    ha="center", va="center", fontsize=12, color="#888")
            ax.set_axis_off()
            return
        labels = [P.FEATURE_LABELS.get(k, k) for k, _ in contrib][::-1]
        vals = [v for _, v in contrib][::-1]
        colors = ["#c0392b" if v > 0 else "#2e7d32" for v in vals]
        ax.barh(labels, vals, color=colors, edgecolor="white")
        ax.axvline(0, color="black", lw=0.9)
        ax.set_xlabel("对预测温度的影响（°C 当量；红=升温，绿=降温）")
        ax.set_title("单点评估：各特征对预测值的贡献")
        ax.grid(axis="x", alpha=0.3)

    # ==================================================================
    # 关于
    # ==================================================================
    def _build_about_tab(self):
        txt = tk.Text(self.tab_about, wrap="word", font=(FONT_UI, 10),
                      padx=20, pady=16, relief="flat", background="#fbfcfd")
        txt.pack(fill="both", expand=True)
        content = f"""{APP_TITLE}  v{APP_VERSION}

一、软件用途
本软件用于评估广西南宁市地表热环境，预测指定格点的白天
地表温度（LST），并给出热风险等级，供城市规划、绿地布局
与高温健康风险评估参考。

二、模型来源
采用《机器学习项目实战》项目第三阶段训练并保存的模型：
岭回归（alpha=100，含日期趋势特征），在预留测试集上
RMSE 1.44 °C、MAE 1.08 °C、R² 0.473。
模型参数导出为 resources/model_params.json，由纯 numpy 计算，
与 sklearn 预测结果逐位一致。

三、数据输入方式（三种）
1. 手动录入：在「单点评估」页填写地表、地形与气象参数。
2. 导入本地文件：在「批量导入」页导入 CSV。
3. 网络获取：点击「从 Open-Meteo 获取当日气象」，
   自动填入指定日期的气象数据（需联网）。

四、可视化（四项）
· 热风险分布（各风险等级的格点数量）
· 建成度与预测温度散点关系
· 各格点预测温度排序曲线
· 单点评估的特征贡献分解

五、扩展功能
· 热风险分级：按预测温度自动划分为低/中/高/极高四级
· 特征贡献分析：基于线性模型系数分解，解释预测依据
· 实时气象接入：从公开 API 自动填充气象输入
· 批量预测与结果导出：支持整表预测并保存 CSV

六、注意事项
· 模型训练数据为南宁 2024 年 11–12 月，用于其他季节
  或其他城市时结论仅供参考。
· 地表覆盖与地形数据需由遥感影像处理得到，本软件
  不做自动提取。

七、技术信息
界面框架：tkinter（Python 标准库）
图表库：matplotlib
模型格式：JSON 参数 + numpy 推理（不依赖 sklearn/scipy）
"""
        txt.insert("1.0", content)
        txt.config(state="disabled")

    # ==================================================================
    def _build_statusbar(self):
        self.status = ttk.Label(self, text="就绪", anchor="w",
                                relief="sunken", padding=(8, 3))
        self.status.pack(fill="x", side="bottom")

    def _status(self, msg: str):
        self.status.config(text=msg)

    @staticmethod
    def _set_text(widget: tk.Text, text: str):
        widget.config(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.config(state="disabled")


def _setup_selftest_stream():
    """为自检准备可用的 stdout/stderr，返回需要关闭的文件对象。

    两个 Windows 专属陷阱，Mac 上不会出现：

    1. console=False 打包的 exe 是 GUI 子系统程序，没有控制台，
       sys.stdout / sys.stderr 直接是 **None**。此时任何 print()
       都会抛 AttributeError，整个自检崩掉。
    2. 即便有控制台，默认编码是 GBK(936)，print 中文会乱码或抛
       UnicodeEncodeError。

    解决办法：优先把输出重定向到环境变量 NANNING_SELFTEST_LOG
    指定的文件（UTF-8），这样验证脚本不依赖控制台也能读到结果；
    没指定就丢进 os.devnull，至少不会崩。
    """
    log_path = os.environ.get("NANNING_SELFTEST_LOG")
    handle = None

    if log_path:
        try:
            handle = open(log_path, "w", encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            handle = None

    if handle is None and sys.stdout is None:
        try:
            handle = open(os.devnull, "w", encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            handle = None

    if handle is not None:
        sys.stdout = handle
        sys.stderr = handle
        return handle

    # 有真实控制台：改成 UTF-8，避免中文乱码
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    return None


def selftest() -> int:
    """非交互自检：不创建窗口，验证模型加载与预测链路。

    由环境变量 NANNING_SELFTEST=1 或 --selftest 触发，供打包后验证使用。
    成功时打印 SELFTEST-PASS，方便脚本判定。
    """
    handle = _setup_selftest_stream()
    try:
        return _selftest_body()
    finally:
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:  # noqa: BLE001
            pass
        if handle is not None:
            try:
                handle.close()
            except Exception:  # noqa: BLE001
                pass


def _selftest_body() -> int:

    try:
        bundle = P.load_model()
        print(f"[1] 模型加载成功  特征 {len(bundle['features'])} 个")
        print(f"    路径 {bundle['_path']}")

        # 关键：验证 numpy + csv 读取在打包环境中可用
        sample = APP_DIR / "resources" / "sample_input.csv"
        if sample.exists():
            _, rows = P.read_csv(sample)
            rec = P.coerce_row(rows[0])
            print(f"[2] 读取样例 {sample.name}，{len(rows)} 行")
        else:
            rec = {"date": "2024-12-24", "lc_built_frac": 0.5}
            print("[2] 未找到样例，使用内置默认记录")

        r = P.predict_one(bundle, rec)
        print(f"[3] 单点预测成功  {r['lst_pred']:.2f} °C  "
              f"风险={r['risk_level']}  裁剪={r['clipped']}")
        if not (0 < r["lst_pred"] < 60):
            print(f"SELFTEST-FAIL 预测值异常: {r['lst_pred']}")
            return 1

        if sample.exists():
            out = P.predict_rows(bundle, [P.coerce_row(x) for x in rows])
            print(f"[4] 批量预测成功  {len(out)} 条")
            assert "预测LST_C" in out[0]

        print("[5] 特征贡献计算 ...")
        contrib, icept = P.feature_contributions(bundle, rec)
        print(f"    截距 {icept:.2f}，Top1 {contrib[0][0]}")

        # 图表后端检查
        import matplotlib
        print(f"[6] matplotlib 后端 {matplotlib.get_backend()}")

        # 中文字体检查：不验证这个的话，图表会显示成一片方块却不报错
        import warnings
        font = setup_matplotlib_fonts()
        print(f"[7] matplotlib 中文字体 {font or '未找到（中文将显示为方块）'}")
        if font:
            from matplotlib.figure import Figure
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                fig = Figure(figsize=(3, 2), dpi=70)
                ax = fig.add_subplot(111)
                ax.set_title("热风险等级分布")
                ax.set_xlabel("格点数量（个）")
                # os.devnull 在 Windows 上是 "nul"，POSIX 上是 "/dev/null"
                fig.savefig(os.devnull, format="png")
                missing = [w for w in caught
                           if "missing from font" in str(w.message)]
            if missing:
                print(f"SELFTEST-FAIL 中文字体缺字：{font}")
                return 1
            print("    中文渲染正常，无缺字警告")
        else:
            print("SELFTEST-FAIL 未找到可显示中文的字体")
            return 1

        print("SELFTEST-PASS")
        return 0
    except Exception as exc:  # noqa: BLE001
        import traceback
        print(f"SELFTEST-FAIL {type(exc).__name__}: {exc}")
        traceback.print_exc()
        return 1


def main():
    # 支持两种触发方式：命令行参数 --selftest，或环境变量
    if "--selftest" in sys.argv or os.environ.get("NANNING_SELFTEST") == "1":
        sys.exit(selftest())
    try:
        app = App()
        app.mainloop()
    except SystemExit:
        pass
    except Exception:  # noqa: BLE001
        err = traceback.format_exc()
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("启动失败",
                                 "程序启动时发生错误：\n\n" + err[-1500:])
            root.destroy()
        except Exception:  # noqa: BLE001
            print(err, file=sys.stderr)
        raise


if __name__ == "__main__":
    main()