#!/usr/bin/env python3
"""把开题报告从 Markdown 导出为 HTML 与 DOCX。

用法:  python3 export_report.py
输入:  docs/开题报告.md
输出:  docs/开题报告.html, docs/开题报告.docx

依赖:  python-docx, markdown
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
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor
except ImportError:
    sys.exit("缺少 python-docx: pip install python-docx")

ROOT = pathlib.Path(__file__).parent
SRC = ROOT / "docs" / "开题报告.md"
OUT_HTML = ROOT / "docs" / "开题报告.html"
OUT_DOCX = ROOT / "docs" / "开题报告.docx"

ACCENT = RGBColor(0x0B, 0x5F, 0x8A)
INK = RGBColor(0x1A, 0x1A, 0x1A)

CSS = """
:root{--ink:#1a1a1a;--muted:#5b6472;--line:#d8dee9;--accent:#0b5f8a;--bg-alt:#f6f8fa;}
*{box-sizing:border-box;}
body{margin:0 auto;padding:48px 56px;max-width:920px;color:var(--ink);
font-family:-apple-system,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
font-size:15px;line-height:1.85;background:#fff;}
h1{font-size:26px;line-height:1.4;border-bottom:3px solid var(--accent);padding-bottom:14px;margin:0 0 28px;}
h2{font-size:20px;margin:44px 0 16px;padding-left:12px;border-left:5px solid var(--accent);}
h3{font-size:16.5px;margin:30px 0 12px;color:#243b53;}
h4{font-size:15px;margin:22px 0 10px;color:#334e68;}
p{margin:12px 0;}
strong{color:#0f2b46;}
hr{border:0;border-top:1px solid var(--line);margin:36px 0;}
table{border-collapse:collapse;width:100%;margin:18px 0;font-size:13.5px;display:block;overflow-x:auto;}
th,td{border:1px solid var(--line);padding:9px 12px;text-align:left;vertical-align:top;}
th{background:var(--bg-alt);font-weight:600;white-space:nowrap;}
tr:nth-child(even) td{background:#fbfcfd;}
code{background:#eef2f6;padding:2px 6px;border-radius:4px;font-size:0.88em;
font-family:"SF Mono",Menlo,Consolas,monospace;color:#0f4c75;}
pre{background:#1f2933;color:#e6edf3;padding:18px 20px;border-radius:8px;overflow-x:auto;
font-size:12.5px;line-height:1.6;font-family:"SF Mono",Menlo,Consolas,monospace;}
pre code{background:none;color:inherit;padding:0;font-size:inherit;}
blockquote{margin:18px 0;padding:14px 18px;background:#fff8e6;border-left:4px solid #e6a23c;color:#5c4813;}
blockquote p{margin:6px 0;}
ul,ol{padding-left:26px;margin:12px 0;}
li{margin:6px 0;}
a{color:var(--accent);}
@media print{
  body{padding:0;max-width:none;font-size:11.5pt;line-height:1.7;}
  h2{page-break-after:avoid;} h3{page-break-after:avoid;}
  table,pre,blockquote{page-break-inside:avoid;}
  @page{margin:18mm 16mm;}
}
"""


def export_html(md_text: str) -> None:
    body = markdown.markdown(
        md_text, extensions=["tables", "fenced_code", "toc", "attr_list"]
    )
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>开题报告：南宁地表热岛强度归因与预测</title>
<style>{CSS}</style>
</head>
<body>
{body}
</body>
</html>"""
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"  HTML -> {OUT_HTML}  ({len(html):,} bytes)")


# --------------------------- DOCX ---------------------------

INLINE = re.compile(r"(\*\*.+?\*\*|`[^`]+`|\*[^*]+\*)")


def set_cn_font(run, name="Microsoft YaHei", size=None, bold=None, color=None):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), name)
    rfonts.set(qn("w:ascii"), name)
    rfonts.set(qn("w:hAnsi"), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = color


def add_inline(par, text, size=10.5, color=INK):
    """把 **粗体** / `代码` / *斜体* 拆成多个 run。"""
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            r = par.add_run(part[2:-2])
            set_cn_font(r, size=size, bold=True, color=RGBColor(0x0F, 0x2B, 0x46))
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            r = par.add_run(part[1:-1])
            set_cn_font(r, name="Consolas", size=size - 0.5, color=RGBColor(0x0F, 0x4C, 0x75))
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            r = par.add_run(part[1:-1])
            set_cn_font(r, size=size, color=color).italic = True
        else:
            r = par.add_run(part)
            set_cn_font(r, size=size, color=color)
    return par


def shade(cell, hex_fill):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcpr.append(shd)


def build_docx(md_text: str) -> None:
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = sec.bottom_margin = Pt(56)
    sec.left_margin = sec.right_margin = Pt(64)

    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")

    lines = md_text.split("\n")
    i = 0
    in_code = False
    code_buf = []
    table_buf = []
    list_stack = []  # ('ul'|'ol', level)

    def flush_table():
        nonlocal table_buf
        if not table_buf:
            return
        rows = [r for r in table_buf if not re.match(r"^\s*\|[\s:|-]+\|\s*$", r)]
        grid = []
        for r in rows:
            cells = [c.strip() for c in r.strip().strip("|").split("|")]
            grid.append(cells)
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
                txt = row[ci] if ci < len(row) else ""
                cell.text = ""
                p = cell.paragraphs[0]
                p.paragraph_format.space_before = Pt(2)
                p.paragraph_format.space_after = Pt(2)
                add_inline(p, txt, size=9)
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
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(6)
        p.paragraph_format.left_indent = Pt(8)
        r = p.add_run("\n".join(code_buf))
        set_cn_font(r, name="Consolas", size=8.5, color=RGBColor(0x1F, 0x29, 0x33))
        ppr = p._element.get_or_add_pPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:fill"), "F2F4F7")
        ppr.append(shd)
        code_buf = []

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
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

        if stripped.startswith("|") and stripped.endswith("|"):
            table_buf.append(line)
            i += 1
            continue
        flush_table()

        if not stripped:
            i += 1
            continue

        if set(stripped) <= {"-", "="} and len(stripped) >= 3:
            p = doc.add_paragraph()
            ppr = p._element.get_or_add_pPr()
            pbdr = OxmlElement("w:pBdr")
            bottom = OxmlElement("w:bottom")
            bottom.set(qn("w:val"), "single")
            bottom.set(qn("w:sz"), "6")
            bottom.set(qn("w:color"), "D8DEE9")
            pbdr.append(bottom)
            ppr.append(pbdr)
            i += 1
            continue

        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            level, text = len(m.group(1)), m.group(2)
            if level == 1:
                p = doc.add_paragraph()
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(16)
                add_inline(p, text, size=19)
                for r in p.runs:
                    r.bold = True
                    r.font.color.rgb = ACCENT
                ppr = p._element.get_or_add_pPr()
                pbdr = OxmlElement("w:pBdr")
                bottom = OxmlElement("w:bottom")
                bottom.set(qn("w:val"), "single")
                bottom.set(qn("w:sz"), "18")
                bottom.set(qn("w:color"), "0B5F8A")
                pbdr.append(bottom)
                ppr.append(pbdr)
            elif level == 2:
                p = doc.add_paragraph()
                p.paragraph_format.space_before = Pt(18)
                p.paragraph_format.space_after = Pt(8)
                add_inline(p, text, size=14.5)
                for r in p.runs:
                    r.bold = True
                    r.font.color.rgb = ACCENT
            else:
                p = doc.add_paragraph()
                p.paragraph_format.space_before = Pt(12)
                p.paragraph_format.space_after = Pt(6)
                add_inline(p, text, size=11.5)
                for r in p.runs:
                    r.bold = True
            i += 1
            continue

        if stripped.startswith(">"):
            txt = stripped.lstrip("> ").strip()
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Pt(14)
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(6)
            add_inline(p, txt, size=10)
            ppr = p._element.get_or_add_pPr()
            shd = OxmlElement("w:shd")
            shd.set(qn("w:val"), "clear")
            shd.set(qn("w:fill"), "FFF8E6")
            ppr.append(shd)
            i += 1
            continue

        m = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", line)
        if m:
            indent, marker, text = m.group(1), m.group(2), m.group(3)
            level = len(indent) // 2
            style = "List Number" if marker[0].isdigit() else "List Bullet"
            try:
                p = doc.add_paragraph(style=style)
            except KeyError:
                p = doc.add_paragraph()
            p.paragraph_format.left_indent = Pt(18 + 16 * level)
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            add_inline(p, text, size=10.5)
            i += 1
            continue

        text = stripped
        if text.startswith("**") and text.endswith("**") and text.count("**") == 2:
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(8)
            p.paragraph_format.space_after = Pt(4)
        else:
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(6)
            p.paragraph_format.line_spacing = 1.5
        add_inline(p, text, size=10.5)
        i += 1

    flush_table()
    flush_code()
    doc.save(OUT_DOCX)
    print(f"  DOCX -> {OUT_DOCX}  ({OUT_DOCX.stat().st_size:,} bytes)")


def main():
    if not SRC.exists():
        sys.exit(f"找不到源文件: {SRC}")
    md_text = SRC.read_text(encoding="utf-8")
    print(f"源文件: {SRC}  ({len(md_text):,} 字符)")
    export_html(md_text)
    build_docx(md_text)
    print("完成。")


if __name__ == "__main__":
    main()