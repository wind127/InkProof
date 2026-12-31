"""Exercise public adapters with physical source lines and real Word packages."""

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.shared import Inches

from inkproof.documents import apply_edits, make_validator, parse_document, validate_edit, validate_edits


def change(block, before, after, start=0):
    return dict(block=block, start=start, end=start + len(before), before=before, after=after)


def test_yaml_document_end_unlocks_body_but_preserves_front_matter():
    raw = b"---\ntitle: draft\n...\ndraft"
    with pytest.raises(ValueError):
        apply_edits("x.md", raw, [change("L2", "draft", "final", 7)])
    assert apply_edits("x.md", raw, [change("L4", "draft", "final")]) == b"---\ntitle: draft\n...\nfinal"


def test_yaml_dashes_inside_title_do_not_expose_metadata():
    raw = b"---\ntitle: first --- last\nstatus: draft\n---\nbody"
    with pytest.raises(ValueError):
        apply_edits("x.md", raw, [change("L3", "draft", "final", 8)])


def test_markdown_preserves_bom_mixed_endings_and_original_coordinates():
    text = "# 模型评估\r\n \t \n  🧪A提高了20%，A提高了20%。\r末段"
    raw = b"\xef\xbb\xbf" + text.encode()
    blocks = parse_document("实验.MD", raw)
    assert [b["id"] for b in blocks] == ["L1", "L3", "L4"]
    assert blocks[1]["text"] == text.splitlines()[2]
    assert apply_edits("实验.md", raw, []) == raw
    edits = [change("L3", "A", "方案甲", 3), change("L3", "20%", "25%", blocks[1]["text"].rindex("20%"))]
    validate_edits("实验.md", raw, edits)
    out = apply_edits("实验.md", raw, edits)
    assert out == b"\xef\xbb\xbf" + text.replace("A", "方案甲", 1).replace("20%。", "25%。").encode()
    assert apply_edits("实验.md", raw, edits[::-1]) == out


@pytest.mark.parametrize("name,data", [("x.txt", b"abc"), ("x.md", b"\xff"), ("x.tex", b"a\0b")])
def test_invalid_input(name, data):
    with pytest.raises(ValueError):
        parse_document(name, data)


@pytest.mark.parametrize(
    "bad",
    [
        {"start": -1},
        {"start": False},
        {"start": 1},
        {"start": 0.0},
        {"end": 0},
        {"end": 4},
        {"block": "L2"},
        {"block": []},
        {"before": "X"},
        {"after": "x\r\ny"},
        {"after": None},
        {"after": "\t"},
        {"after": "\u2028"},
        {"after": "\udfff"},
    ],
)
def test_rejects_stale_anchors_and_illegal_replacements(bad):
    with pytest.raises(ValueError):
        validate_edit("x.tex", b"abc", change("L1", "a", "b") | bad)


def test_overlapping_edits_fail_instead_of_applying_partially():
    with pytest.raises(ValueError, match="重叠"):
        apply_edits("x.md", b"abc", [change("L1", "ab", "foo"), change("L1", "bc", "bar", 1)])


@pytest.mark.parametrize(
    "suffix,text,target",
    [
        ("tex", r"如 \citep[表 2]{Wang2024} 所示", "Wang2024"),
        ("tex", r"见图 \ref{fig:a}。", "fig:a"),
        ("tex", r"源码 \verb|x+y|。", "x+y"),
        ("tex", r"\caption{含 \textbf{嵌套} 结构}", "结构"),
        ("tex", r"方法 \(x=y\) 不变", "x=y"),
        ("tex", "首行\n\\begin{align*}\nx=y\n\\end{align*}", "x=y"),
        ("tex", "文中说明 % 批注", "批注"),
        ("tex", r"公式 $e=mc^2$。", "mc"),
        ("md", "---\ntitle: 示例\n---\n正文", "示例"),
        ("md", "~~~py\nprint('hello')\n~~~", "hello"),
        ("md", "例子 \x60print(42)\x60", "42"),
        ("md", "论证 [@wang2024]。", "wang"),
        ("md", "看[图表](fig1.png)。", "fig1"),
        ("md", "看[图表](example(2).png)。", "png"),
        ("md", "<!--注释\n保留此句\n-->\n正文", "此句"),
        ("md", "文献[15]。", "15"),
        ("md", "## 实验", "##"),
        ("md", "正文\n$$\na=b\n$$\n末尾", "a=b"),
    ],
)
def test_preserves_source_syntax(suffix, text, target):
    name, raw = "x." + suffix, text.encode()
    block = next(b for b in parse_document(name, raw) if target in b["text"])
    with pytest.raises(ValueError, match="排版"):
        apply_edits(name, raw, [change(block["id"], target, "代替", block["text"].index(target))])


@pytest.mark.parametrize(
    "text",
    [
        "示例 `a ``` b `` sample ` 正文",
        "示例 `a ``` sample ` 正文",
        "```sample``` 正文",
        "> ```sample``` 正文",
        "示例 ``a ````` b ``` sample `` 正文",
        "示例 `a ```\n后续 `` sample ` 正文",
        "> ~~~py\n> sample\n> ~~~~\n正文",
        "> > ~~~\n> > sample\n> > ~~~\n正文",
        "- ~~~py\n  sample\n  ~~~\n正文",
        "1. ```md\n   sample\n   ```\n正文",
        "> - ~~~\n>   sample\n>   ~~~\n正文",
        "> ~~~\n> sample\n正文",
        "~~~\n> ~~~\nsample\n~~~\n正文",
    ],
)
def test_markdown_code_stays_protected_but_following_prose_can_change(text):
    raw = text.encode()
    blocks = parse_document("x.md", raw)

    def replace(word):
        block = next(b for b in blocks if word in b["text"])
        return change(block["id"], word, "修改", block["text"].index(word))

    with pytest.raises(ValueError, match="排版"):
        validate_edit("x.md", raw, replace("sample"))
    with pytest.raises(ValueError, match="排版"):
        apply_edits("x.md", raw, [replace("正文"), replace("sample")])
    assert apply_edits("x.md", raw, [replace("正文")]) == text.replace("正文", "修改").encode()


def test_tex_even_backslashes_do_not_escape_closing_dollar():
    text = r"公式 $a\\$ 正文"
    edit = change("L1", "正文", "修改", text.index("正文"))
    assert apply_edits("x.tex", text.encode(), [edit]) == text.replace("正文", "修改").encode()
    text = r"公式 $a\$b$ 正文"
    with pytest.raises(ValueError, match="排版"):
        apply_edits("x.tex", text.encode(), [change("L1", "b", "c", text.index("b"))])


def test_can_edit_prose_near_tex_math_and_citations():
    raw = r"\begin{document}由 $a=1$ 可知结果显著提升\cite{Wang}。".encode()
    text = raw.decode()
    result = apply_edits("x.tex", raw, [change("L1", "显著", "", text.index("显著"))])
    assert result == text.replace("显著", "").encode()
    with pytest.raises(ValueError):
        apply_edits("x.tex", raw, [change("L1", "显著", r"\foo", text.index("显著"))])


def test_two_individually_plain_edits_cannot_introduce_one_markup_command():
    raw = b"AB"
    edits = [change("L1", "A", "-"), change("L1", "B", " ", 1)]
    validate = make_validator("x.md", raw)
    for edit in edits:
        validate(edit)
    with pytest.raises(ValueError, match="排版"):
        apply_edits("x.md", raw, edits)


def save(doc):
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


def package(xml, other=None):
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", xml)
        if other:
            z.writestr(*other)
    return stream.getvalue()


def test_docx_changes_same_style_runs_and_preserves_every_other_part():
    doc = Document()
    doc.add_paragraph()
    p = doc.add_paragraph()
    p.paragraph_format.tab_stops.add_tab_stop(Inches(1))
    p.add_run("假设").bold = True
    p.add_run("A的")
    p.add_run("效果显")
    p.add_run("著提升。")
    doc.add_table(1, 1).cell(0, 0).text = "表格不改"
    doc.sections[0].header.paragraphs[0].text = "页眉不改"
    doc.add_paragraph("参考文献")
    raw = save(doc)
    blocks = parse_document("x.docx", raw)
    assert [(b["id"], b["text"]) for b in blocks] == [
        ("P2", "假设A的效果显著提升。"),
        ("P3", "参考文献"),
    ]
    assert apply_edits("x.docx", raw, []) == raw
    edits = [change("P2", "效果显著提升", "观察值较高", 4), change("P2", "假设", "假说")]
    changed = apply_edits("x.docx", raw, edits)
    reloaded = Document(BytesIO(changed))
    assert reloaded.paragraphs[1].text == "假说A的观察值较高。"
    assert reloaded.paragraphs[1].runs[0].bold
    assert len(reloaded.paragraphs[1].runs) == 4
    assert reloaded.tables[0].cell(0, 0).text == "表格不改"
    assert reloaded.sections[0].header.paragraphs[0].text == "页眉不改"
    with ZipFile(BytesIO(raw)) as a, ZipFile(BytesIO(changed)) as b:
        assert a.namelist() == b.namelist()
        for part in a.namelist():
            if part == "word/document.xml":
                expected = (
                    a.read(part)
                    .decode()
                    .replace("假设", "假说")
                    .replace("效果显", "观察值较高")
                    .replace("著提升。", "。")
                )
                assert b.read(part) == expected.encode()
            else:
                assert b.read(part) == a.read(part)


def test_docx_escaping_whitespace_multiple_offsets_and_insertions():
    doc = Document()
    p = doc.add_paragraph()
    p.add_run("前").italic = True
    p.add_run("中段")
    p.add_run("后").bold = True
    raw = save(doc)
    edits = [
        change("P1", "中", " <&> ", 1),
        change("P1", "段", "段落", 2),
        change("P1", "前", "序前"),
        change("P1", "后", "后文", 3),
    ]
    result = apply_edits("test.docx", raw, edits)
    p = Document(BytesIO(result)).paragraphs[0]
    assert p.text == "序前 <&> 段落后文"
    assert p.runs[0].italic and p.runs[-1].bold
    assert 'xml:space="preserve"' in p.runs[1]._r.xml
    with pytest.raises(ValueError, match="格式"):
        apply_edits("test.docx", raw, [change("P1", "前中", "误改")])


def test_word_fields_links_math_and_breaks_are_read_only():
    doc = Document()
    p = doc.add_paragraph("报告")
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    m = "http://schemas.openxmlformats.org/officeDocument/2006/math"
    p._p.append(parse_xml(f'<w:r xmlns:w="{w}"><w:fldChar w:fldCharType="begin"/></w:r>'))
    p._p.append(parse_xml(f'<w:r xmlns:w="{w}"><w:instrText>REF A</w:instrText></w:r>'))
    p._p.append(parse_xml(f'<w:r xmlns:w="{w}"><w:fldChar w:fldCharType="separate"/></w:r>'))
    p.add_run("文献")
    p._p.append(parse_xml(f'<w:r xmlns:w="{w}"><w:fldChar w:fldCharType="end"/></w:r>'))
    p._p.append(parse_xml(f'<w:hyperlink xmlns:w="{w}"><w:r><w:t>地址</w:t></w:r></w:hyperlink>'))
    p._p.append(parse_xml(f'<m:oMath xmlns:m="{m}"><m:r><m:t>2x</m:t></m:r></m:oMath>'))
    p.add_run("提升\t过快。")
    raw = save(doc)
    text = parse_document("a.docx", raw)[0]["text"]
    assert text == "报告文献地址〔公式〕提升\t过快。"
    for needle in ("文献", "地址", "公式", "升\t过"):
        with pytest.raises(ValueError, match="字段"):
            validate_edit("a.docx", raw, change("P1", needle, "不可改", text.index(needle)))
    edit = change("P1", text, text.replace("提升", "增加"))
    out = apply_edits("a.docx", raw, [edit])
    assert parse_document("a.docx", out)[0]["text"] == text.replace("提升", "增加")


def test_manually_numbered_references_remain_intact_in_word():
    doc = Document()
    p = doc.add_paragraph("参考[1,")
    p.add_run(" 2–5]和［6］。")
    raw = save(doc)
    validate = make_validator("a.docx", raw)
    for token in ("2", "6"):
        with pytest.raises(ValueError, match="文献编号"):
            validate(change("P1", token, "7", p.text.index(token)))
    validate(change("P1", "参考", "参照"))


def test_word_multi_paragraph_field_and_anchored_text_box():
    xml = """<x:document xmlns:x="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
      <x:body>
        <x:p><x:r><x:fldChar x:fldCharType="begin"/></x:r></x:p>
        <x:p><x:r><x:t>不可改</x:t></x:r></x:p>
        <x:p><x:r>
          <x:fldChar x:fldCharType="end"/><x:t>可改</x:t>
          <x:drawing><x:txbxContent><x:p><x:r><x:t>文本框</x:t></x:r></x:p></x:txbxContent></x:drawing>
        </x:r></x:p>
      </x:body></x:document>"""
    raw = package(xml.encode())
    assert [block["text"] for block in parse_document("a.docx", raw)] == ["不可改", "可改〔图〕"]
    with pytest.raises(ValueError, match="字段"):
        validate_edit("a.docx", raw, change("P2", "不可改", "误改"))
    out = apply_edits("a.docx", raw, [change("P3", "可改", "新文")])
    with ZipFile(BytesIO(out)) as z:
        assert z.read("word/document.xml").decode() == xml.replace(">可改<", ">新文<")


@pytest.mark.parametrize(
    "bad",
    [
        b"not a zip",
        package(b"<x/>"),
        package(b"not XML"),
        package(b"<!DOCTYPE x><x/>"),
        package(b"<x/>", ("../outside", b"1")),
        package(b"<x/>", ("WORD/DOCUMENT.XML", b"1")),
        package(b"<x/>", ("word/media/huge", b"0" * 2_000_000)),
    ],
    ids=["non-zip", "no-body", "invalid-xml", "doctype", "path", "duplicate", "ratio"],
)
def test_docx_invalid_or_unsafe_packages(bad):
    with pytest.raises(ValueError, match="DOCX"):
        parse_document("a.docx", bad)


@pytest.mark.parametrize("suffix", ["tex", "md", "docx"])
def test_validators_reuse_immutable_snapshot_across_success_and_failure(suffix):
    doc = Document()
    doc.add_paragraph("作者结论")
    name = "x." + suffix
    data = save(doc) if suffix == "docx" else "作者结论".encode()
    key = "P1" if suffix == "docx" else "L1"
    validate = make_validator(name, data)
    assert validate(change(key, "结论", "所得结果", 2)) is None
    with pytest.raises(ValueError, match="原文"):
        validate(change(key, "所得", "其他", 2))
    assert validate(change(key, "结论", "观点", 2)) is None
    assert parse_document(name, data)[0]["text"] == "作者结论"
