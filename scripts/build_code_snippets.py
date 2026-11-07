"""Extract the key implementation snippets and render them for Word.

Pasting source code from a chat window or a Markdown file into Word
produces badly spaced output. Two Word defaults cause it:

* ``autoSpaceDE`` and ``autoSpaceDN`` are on by default in Chinese Word and
  insert extra space wherever Latin and CJK characters meet. Code mixes the
  two constantly, so every identifier next to a Chinese comment is pushed
  apart.
* Four-space indentation is roughly two Chinese characters wide in the body
  font, so nested blocks drift far to the right.

This script extracts the snippets from the tracked sources, converts the
indentation to paragraph level indents, wraps long lines, and renders them
with the Word spacing switches turned off and a fixed line pitch. The result
is plain, tightly packed text: no shaded background, no frame, no space
before or after, and no gap between the CJK and Latin characters of a line.

Run from the repository root:

    python scripts/build_code_snippets.py

It writes deliverables/关键代码摘录.docx (insertable into the report),
deliverables/关键代码摘录.md (a paste-ready plain-text version) and
artifacts/audit/code_snippets.json (the extraction record).
"""

from __future__ import annotations

import json
import re
import textwrap
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "deliverables"
AUDIT = ROOT / "artifacts" / "audit"

CODE_FONT = "Consolas"
CODE_SIZE = Pt(9)
CODE_LINE = Pt(12)
INDENT_INCHES = 0.18

# Geometry of the code column, used to wrap long lines at the width Word
# actually offers. Letter page, 0.85 inch margins on both sides.
PAGE_WIDTH_INCHES = 8.5
MARGIN_INCHES = 0.85
TEXT_WIDTH_PT = (PAGE_WIDTH_INCHES - 2 * MARGIN_INCHES) * 72
# Consolas advances 0.55 em per character.
CHAR_WIDTH_PT = 0.55 * CODE_SIZE.pt
INDENT_PT = INDENT_INCHES * 72


def chars_for_level(level: int) -> int:
    """Return how many characters fit on one line at the given indent level."""
    available = TEXT_WIDTH_PT - level * INDENT_PT
    return max(20, int(available / CHAR_WIDTH_PT) - 1)


# (identifier, source file, first line marker, number of lines, one-line reason)
SNIPPETS = (
    (
        "传输编码：base64 安全回退",
        "src/spam_classifier/email_parser.py",
        'if token == "base64":',
        16,
        "标准库宽松解码会把明文变成随机字节且不报错，故严格解码后再判明文。",
    ),
    (
        "未解码编码块的判别",
        "src/spam_classifier/email_parser.py",
        "def _encoded_blob(text: str) -> bool:",
        6,
        "以空格为判据区分散文与编码块，可拦住双重编码。",
    ),
    (
        "并查集分组：近似重复连成组",
        "src/spam_classifier/data_split.py",
        "        a, b = sorted((find(first), find(second)))",
        20,
        "合并方向确定，结果与遍历顺序无关；组内任一封为开发样本则整组进训练侧。",
    ),
    (
        "整组贪心分配",
        "src/spam_classifier/data_split.py",
        "def assign_splits(representatives: list[dict], *, seed: int, ratios: dict) -> list[dict]:",
        33,
        "成本只算增量，且用签名打破平局，保证同一 seed 得到同一划分。",
    ),
    (
        "指纹链：加载即校验",
        "src/spam_classifier/model_inputs.py",
        '    feature_sha = source_sha256(root, FEATURE_SOURCES)',
        7,
        "代码改动而产物未重跑时直接拒绝加载，杜绝旧产物配新代码。",
    ),
    (
        "源码哈希归一化换行符",
        "src/spam_classifier/dataset.py",
        "def source_sha256(root: Path, names: tuple[str, ...]) -> str:",
        9,
        "Windows 检出为 CRLF、Linux 为 LF，不归一化则哈希永远对不上。",
    ),
    (
        "只读测试集：整份读缓存但只返回所请求 ID",
        "src/spam_classifier/experiment_io.py",
        "def read_records(root: Path, rows_by_split: dict[str, list[dict]], expected_cache_sha: str) -> dict[str, list[dict]]:",
        28,
        "哈希必须读完整份，但只返回明确请求的 ID，从结构上杜绝误用测试集。",
    ),
    (
        "最终锁校验",
        "src/spam_classifier/experiment_io.py",
        "def verify_lock(root: Path) -> dict:",
        26,
        "把不调阈值、不重拟合等约束写进机器可校验的契约。",
    ),
)


def extract(relative: str, marker: str, count: int) -> str:
    """Return the requested source block, located by an exact stripped line."""
    lines = (ROOT / relative).read_text(encoding="utf-8").splitlines()
    start = next((index for index, line in enumerate(lines) if line.strip() == marker.strip()), None)
    if start is None:
        raise KeyError(f"marker not found in {relative}: {marker}")
    block = lines[start:start + count]
    while block and not block[-1].strip():
        block.pop()
    return "\n".join(block)


def to_word_friendly(text: str) -> list[tuple[int, str]]:
    """Split the snippet into (indent level, line) pairs.

    Indentation is carried as a level, not as literal tabs or spaces. Literal
    tabs accumulate in Word: the default tab stop is half an inch, so a line
    indented four levels sits two inches in and is pushed past the text
    column, where Word wraps it and doubles its line pitch. Paragraph level
    indentation is measured from the margin and cannot accumulate.
    """
    prepared = []
    for line in text.splitlines():
        expanded = line.replace("\t", "    ")
        indent = len(expanded) - len(expanded.lstrip(" "))
        body = expanded.strip()
        if not body:
            continue
        level = indent // 4
        wrapped = textwrap.wrap(body, width=chars_for_level(level), break_long_words=False,
                                break_on_hyphens=False) or [""]
        prepared.append((level, wrapped[0]))
        for continuation in wrapped[1:]:
            prepared.append((level + 1, continuation))
    return prepared


def disable_auto_spacing(paragraph) -> None:
    """Turn off the Word switches that insert space between CJK and Latin.

    ``autoSpaceDE`` adds space between East Asian and Latin text, and
    ``autoSpaceDN`` between East Asian text and numbers. A code line such as
    ``if token == "base64":`` mixes the two constantly, so both must be off
    or every mixed boundary is pushed apart.
    """
    properties = paragraph._p.get_or_add_pPr()
    for tag in ("w:autoSpaceDE", "w:autoSpaceDN"):
        element = OxmlElement(tag)
        element.set(qn("w:val"), "0")
        properties.append(element)
    element = OxmlElement("w:adjustRightInd")
    element.set(qn("w:val"), "0")
    properties.append(element)


def code_paragraph(document, level: int, text: str):
    """One Word paragraph for a single code line.

    Each line is its own paragraph so the line pitch is set by the paragraph
    spacing alone, with no paragraph space before or after. The indentation
    comes from the paragraph indent rather than from literal tabs, which
    would accumulate and push deep lines past the text column.
    """
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    formatting = paragraph.paragraph_format
    formatting.first_line_indent = Pt(0)
    formatting.left_indent = Inches(INDENT_INCHES * level)
    formatting.right_indent = Pt(0)
    formatting.space_before = Pt(0)
    formatting.space_after = Pt(0)
    formatting.line_spacing = CODE_LINE
    formatting.widow_control = False
    disable_auto_spacing(paragraph)
    run = paragraph.add_run(text)
    run.font.name = CODE_FONT
    run.font.size = CODE_SIZE
    run.font.color.rgb = RGBColor(0x1A, 0x1A, 0x1A)
    fonts = run._element.get_or_add_rPr().get_or_add_rFonts()
    for key in list(fonts.attrib):
        if "theme" in key.lower():
            del fonts.attrib[key]
    fonts.set(qn("w:ascii"), CODE_FONT)
    fonts.set(qn("w:hAnsi"), CODE_FONT)
    fonts.set(qn("w:eastAsia"), CODE_FONT)
    return paragraph


def note(document, text: str) -> None:
    paragraph = document.add_paragraph()
    formatting = paragraph.paragraph_format
    formatting.first_line_indent = Pt(0)
    formatting.left_indent = Pt(6)
    formatting.space_before = Pt(0)
    formatting.space_after = Pt(12)
    formatting.line_spacing = Pt(15)
    run = paragraph.add_run(text)
    run.font.name = "宋体"
    run.font.size = Pt(9.5)
    run.font.color.rgb = RGBColor(0x44, 0x44, 0x4C)
    fonts = run._element.get_or_add_rPr().get_or_add_rFonts()
    fonts.set(qn("w:eastAsia"), "宋体")


def heading(document, index: int, title: str, source: str) -> None:
    paragraph = document.add_paragraph()
    formatting = paragraph.paragraph_format
    formatting.first_line_indent = Pt(0)
    formatting.space_before = Pt(10)
    formatting.space_after = Pt(3)
    formatting.keep_with_next = True
    run = paragraph.add_run(f"{index}. {title}")
    run.font.name = "黑体"
    run.font.size = Pt(11)
    run.bold = True
    fonts = run._element.get_or_add_rPr().get_or_add_rFonts()
    fonts.set(qn("w:eastAsia"), "黑体")
    tail = paragraph.add_run(f"    {source}")
    tail.font.name = "Consolas"
    tail.font.size = Pt(8.5)
    tail.font.color.rgb = RGBColor(0x70, 0x70, 0x7A)


def build() -> dict:
    document = Document()
    section = document.sections[0]
    section.left_margin = Inches(0.85)
    section.right_margin = Inches(0.85)
    section.top_margin = Inches(0.8)
    section.bottom_margin = Inches(0.8)

    title = document.add_paragraph()
    title.paragraph_format.first_line_indent = Pt(0)
    title.paragraph_format.space_after = Pt(4)
    run = title.add_run("关键代码摘录")
    run.font.name = "黑体"
    run.font.size = Pt(16)
    run.bold = True
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "黑体")

    lead = document.add_paragraph()
    lead.paragraph_format.first_line_indent = Pt(0)
    lead.paragraph_format.space_after = Pt(12)
    lead.paragraph_format.line_spacing = Pt(15)
    text = lead.add_run(
        "以下片段摘自本仓库跟踪的源文件，可逐项复核。代码块为纯文本排版："
        "等宽字体、段前段后均为 0、固定行距，并已关闭 Word 自动调整中英文间距的开关，"
        "插入后不会出现灰底、边框或额外空隙。"
    )
    text.font.name = "宋体"
    text.font.size = Pt(9.5)
    text._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "宋体")

    blocks = []
    for index, (label, relative, marker, count, reason) in enumerate(SNIPPETS, 1):
        source_text = extract(relative, marker, count)
        heading(document, index, label, relative)
        lines = to_word_friendly(source_text)
        for level, line in lines:
            code_paragraph(document, level, line)
        note(document, reason)
        blocks.append({
            "index": index,
            "title": label,
            "source": relative,
            "marker": marker,
            "lines": count,
            "reason": reason,
            "code": [f"{'    ' * level}{line}" for level, line in lines],
        })

    OUT.mkdir(exist_ok=True)
    document.save(OUT / "关键代码摘录.docx")

    md = ["# 关键代码摘录", "",
          "以下片段摘自本仓库跟踪的源文件，可逐项复核。粘贴进 Word 后请先关闭"
          "“段落 → 中文版式 → 自动调整中文与西文的间距”，并把行距设为固定值，"
          "即可得到与交付 docx 一致的紧排效果。", ""]
    for block in blocks:
        md.append(f"## {block['index']}. {block['title']}")
        md.append("")
        md.append(f"`{block['source']}`")
        md.append("")
        md.append("```python")
        md.extend(block["code"])
        md.append("```")
        md.append("")
        md.append(block["reason"])
        md.append("")
    # newline="\n" keeps the bytes LF on Windows, which is what the
    # repository's .gitattributes promises for narrative Markdown.
    (OUT / "关键代码摘录.md").write_text("\n".join(md).rstrip() + "\n", encoding="utf-8", newline="\n")

    record = {
        "schema_version": 1,
        "scope": "Extract key implementation snippets and render them Word-safe.",
        "snippet_count": len(blocks),
        "wrap_width_by_level": {str(level): chars_for_level(level) for level in range(8)},
        "indent": "paragraph_indent",
        "indent_inches_per_level": INDENT_INCHES,
        "code_font": CODE_FONT,
        "code_size_pt": 9,
        "line_pitch_pt": 12,
        "word_spacing_switches": ["autoSpaceDE=0", "autoSpaceDN=0", "adjustRightInd=0"],
        "blocks": [{key: block[key] for key in ("index", "title", "source", "lines", "reason")} for block in blocks],
        "passed": True,
    }
    AUDIT.mkdir(parents=True, exist_ok=True)
    (AUDIT / "code_snippets.json").write_bytes(
        (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return record


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False, indent=2))
