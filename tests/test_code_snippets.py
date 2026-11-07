"""Tests for the Word-safe code snippet builder.

The snippet document has to survive being pasted into a Chinese Word
template. Three properties carry that guarantee, and the tests below pin
each one down:

* every code line is its own paragraph, so the line pitch is set by the
  paragraph spacing rather than by the body font;
* the indentation is carried by the paragraph indent, never by literal
  tabs, because Word accumulates tab stops and pushes deep lines past the
  text column where they wrap;
* the CJK and Latin auto spacing switches are off, so a mixed line is not
  pushed apart.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from docx.oxml.ns import qn

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def builder():
    path = ROOT / "scripts" / "build_code_snippets.py"
    spec = importlib.util.spec_from_file_location("build_code_snippets", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_indentation_becomes_a_level_not_a_tab(builder):
    lines = builder.to_word_friendly("def f():\n        return 1\n")
    assert lines == [(0, "def f():"), (2, "return 1")]
    assert not any("\t" in text for _, text in lines)


def test_blank_lines_are_dropped(builder):
    lines = builder.to_word_friendly("a = 1\n\n\nb = 2\n")
    assert lines == [(0, "a = 1"), (0, "b = 2")]


def test_wrapped_lines_nest_under_their_parent(builder):
    width = builder.chars_for_level(0)
    long_line = "alpha beta " * 20
    lines = builder.to_word_friendly(long_line + "\n")
    assert len(lines) > 1
    assert lines[0][0] == 0
    assert lines[1][0] == 1
    assert len(lines[0][1]) <= width


def test_an_unbreakable_identifier_is_never_split(builder):
    identifier = "x" * (builder.chars_for_level(0) + 30)
    lines = builder.to_word_friendly(identifier + "\n")
    assert lines == [(0, identifier)]


def test_wrap_width_shrinks_with_the_indent(builder):
    assert builder.chars_for_level(0) > builder.chars_for_level(4)
    assert builder.chars_for_level(4) >= 20


def test_every_snippet_is_found_in_its_source_file(builder):
    for _label, relative, marker, count, _reason in builder.SNIPPETS:
        text = builder.extract(relative, marker, count)
        assert text.strip()
        assert text.splitlines()[0].strip() == marker.strip()


def test_code_paragraph_disables_the_cjk_spacing_switches(builder, tmp_path):
    from docx import Document

    document = Document()
    builder.code_paragraph(document, 2, "if token == \"base64\":")
    paragraph = document.paragraphs[0]
    properties = paragraph._p.pPr
    assert properties.find(qn("w:autoSpaceDE")).get(qn("w:val")) == "0"
    assert properties.find(qn("w:autoSpaceDN")).get(qn("w:val")) == "0"
    assert properties.find(qn("w:adjustRightInd")).get(qn("w:val")) == "0"


def test_code_paragraph_carries_the_indent_and_a_fixed_pitch(builder):
    from docx import Document

    document = Document()
    paragraph = builder.code_paragraph(document, 2, "return 1")
    formatting = paragraph.paragraph_format
    # python-docx stores indents in twips, so compare with a tolerance.
    assert formatting.left_indent.pt == pytest.approx(builder.INDENT_INCHES * 72 * 2, abs=0.5)
    assert formatting.first_line_indent == builder.Pt(0)
    assert formatting.space_before == builder.Pt(0)
    assert formatting.space_after == builder.Pt(0)
    assert formatting.line_spacing == builder.CODE_LINE
    assert paragraph.runs[0].font.name == builder.CODE_FONT
