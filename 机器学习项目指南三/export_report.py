#!/usr/bin/env python3
"""把数据集报告从 Markdown 导出为 DOCX / HTML。

用法: python export_report.py
输入: docs/建模实验报告.md
输出: docs/建模实验报告.docx, docs/建模实验报告.html
"""
import pathlib
import re
import sys

try:
    import markdown
except ImportError:
    sys.exit("缺少 markdown: pip install markdown")

try:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor
except ImportError:
    sys.exit("缺少 python-docx: pip install python-docx")

ROOT = pathlib.Path(__file__).resolve().parent
SRC = ROOT / "docs" / "建模实验报告.md"
OUT_HTML = ROOT / "docs" / "建模实验报告.html"
OUT_DOCX = ROOT / "docs" / "建模实验报告.docx"

ACCENT = RGBColor(0x0B, 0x5F, 0x8A)
INK = RGBColor(0x1A, 0x1A, 0x1A)

CSS = """
body{margin:0 auto;padding:48px 56px;max-width:900px;color:#1a1a1a;
font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;
font-size:15px;line-height:1.85;}
h1{font-size:25px;border-bottom:3px solid #0b5f8a;padding-bottom:12px;}
h2{font-size:19px;margin:40px 0 14px;padding-left:11px;border-left:5px solid #0b5f8a;}
h3{font-size:16px;margin:26px 0 10px;color:#243b53;}
h4{font-size:14.5px;margin:20px 0 8px;color:#334e68;}
table{border-collapse:collapse;width:100%;margin:16px 0;font-size:13px;display:block;overflow-x:auto;}
th,td{border:1px solid #d8dee9;padding:8px 11px;text-align:left;vertical-align:top;}
th{background:#f6f8fa;font-weight:600;white-space:nowrap;}
tr:nth-child(even) td{background:#fbfcfd;}
code{background:#eef2f6;padding:2px 5px;border-radius:3px;font-size:0.88em;
font-family:"SF Mono",Menlo,Consolas,monospace;color:#0f4c75;}
pre{background:#1f2933;color:#e6edf3;padding:16px 18px;border-radius:7px;
overflow-x:auto;font-size:12.5px;line-height:1.6;}
pre code{background:none;color:inherit;padding:0;}
blockquote{margin:16px 0;padding:12px 16px;background:#fff8e6;
border-left:4px solid #e6a23c;color:#5c4813;}
img{max-width:100%;height:auto;margin:12px 0;border:1px solid #e3e8ee;border-radius:4px;}
@media print{body{padding:0;font-size:11pt;} h2{page-break-after:avoid;}
table,pre,img{page-break-inside:avoid;} @page{margin:16mm;}}
"""


def export_html(md_text):
    body = markdown.markdown(md_text, extensions=["tables", "fenced_code"])
    html = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>建模实验报告 — 刁礼财 2415070130</title><style>{CSS}</style></head>
<body>{body}</body></html>"""
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"  HTML -> {OUT_HTML}  ({len(html):,} bytes)")


INLINE = re.compile(r"(\*\*.+?\*\*|`[^`]+`)")


def set_font(run, name="Microsoft YaHei", size=None, bold=None, color=None):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.append(rf)
    for attr in ("w:eastAsia", "w:ascii", "w:hAnsi"):
        rf.set(qn(attr), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = color


def add_inline(par, text, size=10.5, color=INK):
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            r = par.add_run(part[2:-2])
            set_font(r, size=size, bold=True, color=RGBColor(0x0F, 0x2B, 0x46))
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            r = par.add_run(part[1:-1])
            set_font(r, name="Consolas", size=size - 0.5,
                     color=RGBColor(0x0F, 0x4C, 0x75))
        else:
            r = par.add_run(part)
            set_font(r, size=size, color=color)


def shade(cell, fill):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tcpr.append(shd)


def para_shade(p, fill):
    ppr = p._element.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), fill)
    ppr.append(shd)


def build_docx(md_text):
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = sec.bottom_margin = Pt(54)
    sec.left_margin = sec.right_margin = Pt(60)

    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")

    lines = md_text.split("\n")
    i = 0
    in_code = False
    code_buf = []
    table_buf = []

    def flush_table():
        nonlocal table_buf
        if not table_buf:
            return
        rows = [r for r in table_buf
                if not re.match(r"^\s*\|[\s:|-]+\|\s*$", r)]
        grid = [[c.strip() for c in r.strip().strip("|").split("|")]
                for r in rows]
        if not grid:
            table_buf = []
            return
        ncol = max(len(r) for r in grid)
        tbl = doc.add_table(rows=len(grid), cols=ncol)
        tbl.style = "Table Grid"
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        for ri, row in enumerate(grid):
            for ci in range(ncol):
                cell = tbl.cell(ri, ci)
                cell.text = ""
                p = cell.paragraphs[0]
                p.paragraph_format.space_before = Pt(1)
                p.paragraph_format.space_after = Pt(1)
                add_inline(p, row[ci] if ci < len(row) else "", size=8.5)
                if ri == 0:
                    shade(cell, "F0F4F8")
                    for r in p.runs:
                        r.bold = True
        doc.add_paragraph()
        table_buf = []

    def flush_code():
        nonlocal code_buf
        if not code_buf:
            return
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(5)
        p.paragraph_format.space_after = Pt(5)
        p.paragraph_format.left_indent = Pt(8)
        r = p.add_run("\n".join(code_buf))
        set_font(r, name="Consolas", size=8.5, color=RGBColor(0x1F, 0x29, 0x33))
        para_shade(p, "F2F4F7")
        code_buf = []

    while i < len(lines):
        line = lines[i]
        s = line.strip()

        if s.startswith("```"):
            if in_code:
                in_code = False
                flush_code()
            else:
                flush_table()
                in_code = True
                code_buf = []
            i += 1
            continue
        if in_code:
            code_buf.append(line)
            i += 1
            continue

        if s.startswith("|") and s.endswith("|"):
            table_buf.append(line)
            i += 1
            continue
        flush_table()

        if not s:
            i += 1
            continue

        # 图片
        m = re.match(r"^!\[(.*?)\]\((.*?)\)$", s)
        if m:
            caption, rel = m.group(1), m.group(2)
            # 图片路径相对项目根目录（figures/xxx.png）；也兼容相对 docs/
            path = ROOT / rel
            if not path.exists():
                path = ROOT / "docs" / rel
            if path.exists():
                try:
                    doc.add_picture(str(path), width=Pt(440))
                except Exception as exc:
                    print(f"  [警告] 图片插入失败 {rel}: {exc}")
                    p = doc.add_paragraph()
                    add_inline(p, f"[图: {caption}]", size=9)
            else:
                print(f"  [警告] 图片不存在: {path}")
                p = doc.add_paragraph()
                add_inline(p, f"[图: {caption}]", size=9)
            i += 1
            continue

        if set(s) <= {"-", "="} and len(s) >= 3:
            p = doc.add_paragraph()
            ppr = p._element.get_or_add_pPr()
            pbdr = OxmlElement("w:pBdr")
            b = OxmlElement("w:bottom")
            b.set(qn("w:val"), "single")
            b.set(qn("w:sz"), "6")
            b.set(qn("w:color"), "D8DEE9")
            pbdr.append(b)
            ppr.append(pbdr)
            i += 1
            continue

        m = re.match(r"^(#{1,6})\s+(.*)$", s)
        if m:
            level, text = len(m.group(1)), m.group(2)
            p = doc.add_paragraph()
            if level == 1:
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(14)
                add_inline(p, text, size=18)
                for r in p.runs:
                    r.bold = True
                    r.font.color.rgb = ACCENT
                ppr = p._element.get_or_add_pPr()
                pbdr = OxmlElement("w:pBdr")
                b = OxmlElement("w:bottom")
                b.set(qn("w:val"), "single")
                b.set(qn("w:sz"), "18")
                b.set(qn("w:color"), "0B5F8A")
                pbdr.append(b)
                ppr.append(pbdr)
            elif level == 2:
                p.paragraph_format.space_before = Pt(16)
                p.paragraph_format.space_after = Pt(7)
                add_inline(p, text, size=14)
                for r in p.runs:
                    r.bold = True
                    r.font.color.rgb = ACCENT
            else:
                p.paragraph_format.space_before = Pt(11)
                p.paragraph_format.space_after = Pt(5)
                add_inline(p, text, size=11.5)
                for r in p.runs:
                    r.bold = True
            i += 1
            continue

        if s.startswith(">"):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Pt(12)
            p.paragraph_format.space_before = Pt(5)
            p.paragraph_format.space_after = Pt(5)
            add_inline(p, s.lstrip("> ").strip(), size=9.5)
            para_shade(p, "FFF8E6")
            i += 1
            continue

        m = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", line)
        if m:
            indent, marker, text = m.group(1), m.group(2), m.group(3)
            lvl = len(indent) // 2
            style = "List Number" if marker[0].isdigit() else "List Bullet"
            try:
                p = doc.add_paragraph(style=style)
            except KeyError:
                p = doc.add_paragraph()
            p.paragraph_format.left_indent = Pt(16 + 14 * lvl)
            p.paragraph_format.space_before = Pt(1.5)
            p.paragraph_format.space_after = Pt(1.5)
            add_inline(p, text, size=10)
            i += 1
            continue

        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(5)
        p.paragraph_format.line_spacing = 1.45
        add_inline(p, s, size=10.5)
        i += 1

    flush_table()
    flush_code()
    doc.save(OUT_DOCX)
    print(f"  DOCX -> {OUT_DOCX}  ({OUT_DOCX.stat().st_size:,} bytes)")


def main():
    if not SRC.exists():
        sys.exit(f"找不到源文件: {SRC}")
    md = SRC.read_text(encoding="utf-8")
    print(f"源文件: {SRC}  ({len(md):,} 字符)")
    export_html(md)
    build_docx(md)
    print("完成。")


if __name__ == "__main__":
    main()