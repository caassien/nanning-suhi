#!/usr/bin/env python3
"""把最终项目报告从 Markdown 导出为 DOCX / HTML。

用法: python export_main_report.py
输入: 项目报告.md
输出: 项目报告.docx, 项目报告.html

markdown 只用了基础语法 + 表格 + 围栏代码块，因此这里直接手写解析，
不依赖第三方 markdown 库（打包环境里没装）。

DOCX 样式沿用项目原有报告的规格：
    一级标题 14pt 加粗 #0B5F8A
    二级标题 11.5pt 加粗 #1A1A1A
    正文     10.5pt #1A1A1A
    小标注   9.5pt
    代码     8.5pt Consolas #1F2933
"""
import html
import pathlib
import re

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = pathlib.Path(__file__).resolve().parent
SRC = ROOT / "项目报告.md"
OUT_DOCX = ROOT / "项目报告.docx"
OUT_HTML = ROOT / "项目报告.html"

FONT = "Microsoft YaHei"
MONO = "Consolas"
ACCENT = RGBColor(0x0B, 0x5F, 0x8A)
INK = RGBColor(0x1A, 0x1A, 0x1A)
DEEP = RGBColor(0x0F, 0x2B, 0x46)
CODE_INK = RGBColor(0x1F, 0x29, 0x33)


# ----------------------------------------------------------------------
# 行内标记：**粗体**、`代码`、[文字](链接)
# ----------------------------------------------------------------------
INLINE = re.compile(r"(\*\*.+?\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\)|(?<!\*)\*(?!\*)[^*]+\*(?!\*))")

# 封面字段行：「**课程**：《机器学习项目实战》」
COVER_LINE = re.compile(r"^\*\*[^*]+\*\*[：:]")


def iter_inline(text):
    """把一行拆成 (片段, 类型) 序列，类型为 plain/bold/code/link/italic。"""
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            yield part[2:-2], "bold"
        elif part.startswith("`") and part.endswith("`"):
            yield part[1:-1], "code"
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            yield part[1:-1], "italic"
        else:
            m = re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", part)
            if m:
                yield m.group(1), "link"
            else:
                yield part, "plain"


# ----------------------------------------------------------------------
# 解析 Markdown 成块
# ----------------------------------------------------------------------
def parse_blocks(md_text):
    """返回 [(kind, payload), ...]。

    kind: h1/h2/h3/h4/p/ul/ol/table/code/quote/hr
    """
    lines = md_text.splitlines()
    blocks = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # 围栏代码块
        if stripped.startswith("```"):
            i += 1
            buf = []
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1  # 跳过结束围栏
            blocks.append(("code", "\n".join(buf)))
            continue

        # 分隔线
        if re.fullmatch(r"-{3,}", stripped):
            blocks.append(("hr", None))
            i += 1
            continue

        # 标题
        m = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if m:
            blocks.append((f"h{len(m.group(1))}", m.group(2).strip()))
            i += 1
            continue

        # 表格：当前行含 |，下一行是分隔行
        if "|" in stripped and i + 1 < n and re.fullmatch(
                r"\|?[\s:|-]+\|?[\s:|-]*", lines[i + 1].strip() or "x"):
            header = [c.strip() for c in strip_pipes(stripped)]
            i += 2
            rows = []
            while i < n and "|" in lines[i] and lines[i].strip():
                rows.append([c.strip() for c in strip_pipes(lines[i].strip())])
                i += 1
            blocks.append(("table", (header, rows)))
            continue

        # 引用
        if stripped.startswith(">"):
            buf = []
            while i < n and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip().lstrip(">").strip())
                i += 1
            blocks.append(("quote", " ".join(x for x in buf if x)))
            continue

        # 列表
        m_ul = re.match(r"^[-*]\s+(.*)$", stripped)
        m_ol = re.match(r"^\d+\.\s+(.*)$", stripped)
        if m_ul or m_ol:
            kind = "ul" if m_ul else "ol"
            items = []
            while i < n:
                s = lines[i].strip()
                mm = re.match(r"^[-*]\s+(.*)$", s) if kind == "ul" else \
                    re.match(r"^\d+\.\s+(.*)$", s)
                if not mm:
                    break
                items.append(mm.group(1))
                i += 1
            blocks.append((kind, items))
            continue

        # 图片单独成块
        m_img = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", stripped)
        if m_img:
            blocks.append(("image", (m_img.group(1), m_img.group(2))))
            i += 1
            continue

        # 纯斜体行当图注（避免与列表符号 * 混淆）
        m_cap = re.fullmatch(r"\*([^*].*?)\*", stripped)
        if m_cap and not stripped.startswith("**"):
            blocks.append(("caption", m_cap.group(1)))
            i += 1
            continue

        # 普通段落。
        # 中文 Markdown 习惯把一句话拆成多行不空行，这在渲染时应视为
        # 同一段，直接拼接（不是加空格）。但封面那种"每行一个字段"的
        # 写法不能拼——判据：行首是 **xxx**： 形式则各自成段。
        if COVER_LINE.match(stripped):
            blocks.append(("p", stripped))
            i += 1
            continue

        buf = [stripped]
        i += 1
        while i < n and lines[i].strip() and not re.match(
                r"^(#{1,4}\s|```|[-*]\s|\d+\.\s|>|!\[)", lines[i].strip()):
            nxt = lines[i].strip()
            if COVER_LINE.match(nxt):
                break
            buf.append(nxt)
            i += 1
        blocks.append(("p", "".join(buf)))

    return blocks


def strip_pipes(row):
    row = row.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|"):
        row = row[:-1]
    return row.split("|")


# ----------------------------------------------------------------------
# DOCX
# ----------------------------------------------------------------------
def set_cjk(run, font=FONT):
    """python-docx 的 font.name 对中文不生效，需设置 eastAsia。"""
    run.font.name = font
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), font)
    rfonts.set(qn("w:ascii"), font)
    rfonts.set(qn("w:hAnsi"), font)


def shade(element, hex_fill):
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    element.append(shd)


def add_para(doc, text, size, color, bold=False, space_before=0,
             space_after=4, indent_cm=0.0, mono=False):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(space_before)
    pf.space_after = Pt(space_after)
    pf.line_spacing = 1.5
    if indent_cm:
        pf.left_indent = Cm(indent_cm)
    run = p.add_run(text)
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    set_cjk(run, MONO if mono else FONT)
    return p


def add_inline_para(doc, text, size, color, space_before=0, space_after=4,
                    indent_cm=0.0):
    """正文段落，支持行内粗体/代码/链接。"""
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(space_before)
    pf.space_after = Pt(space_after)
    pf.line_spacing = 1.5
    if indent_cm:
        pf.left_indent = Cm(indent_cm)
    for seg, kind in iter_inline(text):
        run = p.add_run(seg)
        if kind == "code":
            run.font.size = Pt(size - 1)
            run.font.color.rgb = RGBColor(0x0F, 0x4C, 0x75)
            set_cjk(run, MONO)
        elif kind == "bold":
            run.font.size = Pt(size)
            run.font.bold = True
            run.font.color.rgb = DEEP
            set_cjk(run)
        elif kind == "italic":
            run.font.size = Pt(size)
            run.font.italic = True
            run.font.color.rgb = color
            set_cjk(run)
        else:
            run.font.size = Pt(size)
            run.font.color.rgb = color
            set_cjk(run)
    return p


def add_table(doc, header, rows):
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER

    hdr = t.rows[0].cells
    for i, h in enumerate(header):
        hdr[i].text = ""
        p = hdr[i].paragraphs[0]
        p.paragraph_format.space_after = Pt(2)
        run = p.add_run(h.replace("**", ""))
        run.font.size = Pt(9)
        run.font.bold = True
        run.font.color.rgb = DEEP
        set_cjk(run)
        shade(hdr[i]._tc.get_or_add_tcPr(), "F0F4F8")

    for row in rows:
        cells = t.add_row().cells
        for i, val in enumerate(row[:len(header)]):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            p.paragraph_format.space_after = Pt(2)
            run = p.add_run(val.replace("**", ""))
            run.font.size = Pt(9)
            run.font.color.rgb = INK
            set_cjk(run)

    # 表后留白
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def add_code_block(doc, code):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(4)
    pf.space_after = Pt(6)
    pf.line_spacing = 1.05
    pf.left_indent = Cm(0.4)
    shade(p._p.get_or_add_pPr(), "F5F7F9")
    run = p.add_run(code)
    run.font.size = Pt(8.5)
    run.font.color.rgb = CODE_INK
    set_cjk(run, MONO)


def add_image(doc, alt, rel_path, max_width_cm=15.0):
    """插入图片；找不到文件时退化为文字提示，不中断导出。"""
    path = ROOT / rel_path
    if not path.exists():
        add_para(doc, f"[缺图：{alt}（{rel_path}）]", 9,
                 RGBColor(0xC0, 0x39, 0x2B), space_after=4)
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(2)
    p.add_run().add_picture(str(path), width=Cm(max_width_cm))


def add_caption(doc, text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pf = p.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(10)
    run = p.add_run(text)
    run.font.size = Pt(9)
    run.font.italic = True
    run.font.color.rgb = RGBColor(0x5A, 0x67, 0x78)
    set_cjk(run)


def export_docx(md_text):
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.left_margin = Cm(2.4)
    sec.right_margin = Cm(2.4)
    sec.top_margin = Cm(2.2)
    sec.bottom_margin = Cm(2.2)

    blocks = parse_blocks(md_text)
    first_h1 = True

    for kind, payload in blocks:
        if kind == "h1":
            # 第一个 h1 当封面标题，其余当章标题
            if first_h1:
                add_para(doc, payload, 18, ACCENT, bold=True, space_after=14)
                first_h1 = False
            else:
                add_para(doc, payload, 18, ACCENT, bold=True,
                         space_before=16, space_after=8)
        elif kind == "h2":
            add_para(doc, payload, 14, ACCENT, bold=True,
                     space_before=16, space_after=7)
        elif kind == "h3":
            add_para(doc, payload, 11.5, INK, bold=True,
                     space_before=11, space_after=5)
        elif kind == "h4":
            add_para(doc, payload, 11, DEEP, bold=True,
                     space_before=9, space_after=4)
        elif kind == "p":
            add_inline_para(doc, payload, 10.5, INK)
        elif kind in ("ul", "ol"):
            for item in payload:
                p = add_inline_para(doc, item, 10, INK, space_after=2,
                                    indent_cm=0.7)
                # 用项目符号字符模拟列表，保证 Word 里显示一致
                p.runs[0].text = ("• " if kind == "ul" else "· ") + \
                    p.runs[0].text
        elif kind == "table":
            add_table(doc, *payload)
        elif kind == "code":
            add_code_block(doc, payload)
        elif kind == "image":
            add_image(doc, *payload)
        elif kind == "caption":
            add_caption(doc, payload)
        elif kind == "quote":
            add_inline_para(doc, payload, 9.5, RGBColor(0x5C, 0x48, 0x13),
                            space_after=6, indent_cm=0.5)
        elif kind == "hr":
            add_para(doc, "─" * 34, 9, RGBColor(0xC8, 0xD2, 0xDC),
                     space_before=6, space_after=6)

    doc.save(OUT_DOCX)
    return len(doc.paragraphs), len(doc.tables)


# ----------------------------------------------------------------------
# HTML
# ----------------------------------------------------------------------
HTML_CSS = """
:root{--accent:#0b5f8a;--ink:#1a1a1a;--deep:#0f2b46;}
*{box-sizing:border-box;}
body{margin:0 auto;padding:52px 60px;max-width:920px;color:var(--ink);
font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;
font-size:15.5px;line-height:1.85;background:#fff;}
h1{font-size:26px;color:var(--accent);border-bottom:3px solid var(--accent);
padding-bottom:12px;margin:0 0 26px;}
h2{font-size:20px;color:var(--accent);margin:42px 0 16px;padding-left:12px;
border-left:5px solid var(--accent);}
h3{font-size:16.5px;color:var(--ink);margin:28px 0 12px;}
h4{font-size:15px;color:var(--deep);margin:22px 0 10px;}
p{margin:10px 0;}
table{border-collapse:collapse;width:100%;margin:18px 0;font-size:13.5px;
display:block;overflow-x:auto;}
th,td{border:1px solid #d8dee9;padding:9px 12px;text-align:left;
vertical-align:top;}
th{background:#f0f4f8;color:var(--deep);font-weight:600;white-space:nowrap;}
tr:nth-child(even) td{background:#fbfcfd;}
code{background:#eef2f6;padding:2px 6px;border-radius:3px;font-size:.88em;
font-family:"SF Mono",Menlo,Consolas,monospace;color:#0f4c75;}
pre{background:#f5f7f9;border:1px solid #e3e8ee;border-left:4px solid var(--accent);
padding:16px 18px;border-radius:6px;overflow-x:auto;font-size:13px;
line-height:1.6;}
pre code{background:none;color:#1f2933;padding:0;}
blockquote{margin:16px 0;padding:13px 18px;background:#fff8e6;
border-left:4px solid #e6a23c;color:#5c4813;font-size:14.5px;}
hr{border:none;border-top:1px solid #e3e8ee;margin:26px 0;}
figure{margin:22px 0;text-align:center;}
figure img{max-width:100%;height:auto;border:1px solid #e3e8ee;
border-radius:5px;box-shadow:0 1px 4px rgba(0,0,0,.06);}
figcaption{font-size:13px;color:#5a6778;margin-top:8px;}
p.caption{text-align:center;font-size:13.5px;color:#5a6778;
margin:-4px 0 18px;}
strong{color:var(--deep);}
ul,ol{padding-left:26px;margin:10px 0;}
li{margin:5px 0;}
a{color:var(--accent);text-decoration:none;border-bottom:1px solid #bcd6e4;}
@media print{body{padding:0;font-size:11.5pt;}h2{page-break-after:avoid;}
table,pre{page-break-inside:avoid;}@page{margin:18mm;}}
"""


def inline_html(text):
    out = html.escape(text)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"(?<!\*)\*(?!\*)([^*]+)\*(?!\*)", r"<em>\1</em>", out)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    out = re.sub(r"\[([^\]]+)\]\(([^)]+)\)",
                 r'<a href="\2">\1</a>', out)
    return out


def export_html(md_text):
    blocks = parse_blocks(md_text)
    out = []
    in_ul = in_ol = False

    def close_lists():
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    for kind, payload in blocks:
        if kind not in ("ul", "ol"):
            close_lists()

        if kind in ("h1", "h2", "h3", "h4"):
            out.append(f"<{kind}>{inline_html(payload)}</{kind}>")
        elif kind == "p":
            out.append(f"<p>{inline_html(payload)}</p>")
        elif kind == "ul":
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            for it in payload:
                out.append(f"<li>{inline_html(it)}</li>")
        elif kind == "ol":
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            for it in payload:
                out.append(f"<li>{inline_html(it)}</li>")
        elif kind == "table":
            header, rows = payload
            out.append("<table><thead><tr>")
            for h in header:
                out.append(f"<th>{inline_html(h)}</th>")
            out.append("</tr></thead><tbody>")
            for r in rows:
                out.append("<tr>")
                for c in r[:len(header)]:
                    out.append(f"<td>{inline_html(c)}</td>")
                out.append("</tr>")
            out.append("</tbody></table>")
        elif kind == "code":
            out.append(f"<pre><code>{html.escape(payload)}</code></pre>")
        elif kind == "quote":
            out.append(f"<blockquote>{inline_html(payload)}</blockquote>")
        elif kind == "image":
            alt, src = payload
            # 图注用紧跟其后的独立斜体行，这里只放图
            out.append(f'<figure><img src="{html.escape(src)}" '
                       f'alt="{html.escape(alt)}"></figure>')
        elif kind == "caption":
            out.append(f'<p class="caption">{inline_html(payload)}</p>')
        elif kind == "hr":
            out.append("<hr>")

    close_lists()

    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>南宁城市地表热环境评估系统 —— 最终项目报告</title>
<style>{HTML_CSS}</style>
</head>
<body>
{chr(10).join(out)}
</body>
</html>
"""
    OUT_HTML.write_text(doc, encoding="utf-8")


def main():
    if not SRC.exists():
        raise SystemExit(f"找不到源文件：{SRC}")
    md_text = SRC.read_text(encoding="utf-8")
    n_para, n_table = export_docx(md_text)
    export_html(md_text)
    print(f"已生成 {OUT_DOCX.name}（{n_para} 段、{n_table} 表）")
    print(f"已生成 {OUT_HTML.name}")


if __name__ == "__main__":
    main()