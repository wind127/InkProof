"""Lossless, source-anchored edits for thesis drafts.

Offsets count Unicode code points in the original block, never UTF-16 units.
Neither format adapter accepts a replacement document from the reviewer.
"""

from __future__ import annotations

import re
import zipfile
import zlib
from collections import defaultdict
from collections.abc import Callable
from contextlib import contextmanager
from copy import copy
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePath
from xml.parsers import expat
from xml.sax.saxutils import escape

from lxml import etree as ET


def parse_document(name: str, data: bytes) -> list[dict]:
    """Return non-empty physical lines or Word body paragraphs in document order."""
    return _prepare(name, data)[0]


def make_validator(name: str, data: bytes) -> Callable[[dict], None]:
    """Parse once. Check independent proposals against the same immutable draft."""
    _, process = _prepare(name, data)

    def validate(edit):
        process([edit], False)

    return validate


def validate_edit(name: str, data: bytes, edit: dict) -> None:
    validate_edits(name, data, [edit])


def validate_edits(name: str, data: bytes, edits: list[dict]) -> None:
    """Validate an entire batch against one snapshot, without rewriting the ZIP."""
    _, process = _prepare(name, data)
    process(edits, False)


def apply_edits(name: str, data: bytes, edits: list[dict]) -> bytes:
    """Return a new document, or raise ValueError before producing any output."""
    _, process = _prepare(name, data)
    return process(edits, True)


def _prepare(name, data):
    suffix = PurePath(name).suffix.lower()
    if suffix in {".md", ".markdown", ".tex", ".latex"}:
        return _plain(data, suffix in {".tex", ".latex"})
    if suffix != ".docx":
        raise ValueError("仅支持 Markdown、LaTeX 和 DOCX 文档")
    return _word(data)


@contextmanager
def _archive(data):
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            yield archive
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        zlib.error,
        EOFError,
        UnicodeError,
        NotImplementedError,
        ET.XMLSyntaxError,
        expat.ExpatError,
    ) as exc:
        raise ValueError("DOCX 压缩包或正文 XML 损坏，无法安全读取") from exc


_BAD_CHAR = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff\ufffe\uffff]")
_NUMERIC_REFERENCE = re.compile(r"[\[［]\s*\d[\s\d,，、–—-]*[\]］]")


def _checked(source, edits):
    """Reject stale/overlapping anchors first. Apply right to left per block."""
    groups = defaultdict(list)
    for edit in edits:
        if not isinstance(edit, dict) or not edit:
            raise ValueError("每条修改都应包含原文位置和替换文本")
        key, a, b, before, after = (edit.get(k) for k in ("block", "start", "end", "before", "after"))
        if not isinstance(key, str) or key not in source:
            raise ValueError("找不到指定的原文行或段落")
        if type(a) is not int or type(b) is not int or not 0 <= a < b <= len(source[key]):
            raise ValueError(f"{key} 修改范围无效，须选中同一段内的非空原文")
        if source[key][a:b] != before:
            raise ValueError(f"{key} 选中内容与原文不一致，请重新定位")
        if not isinstance(after, str) or not isinstance(before, str):
            raise ValueError(f"{key} 替换内容须为单行文字，不能含控制字符")
        groups[key].append((a, b, after))
    for key, changes in groups.items():
        original = source[key]
        right = len(original)
        candidate = original
        for a, b, after in sorted(changes, reverse=True):
            if b > right:
                raise ValueError(f"{key} 修改范围重叠，请先合并冲突意见")
            right = a
            candidate = candidate[:a] + after + candidate[b:]
            # A reviewer may quote a whole sentence. Keep unchanged boundary
            # runs (including formatted text, references and fields) intact.
            left = a
            while a < b and a - left < len(after) and source[key][a] == after[a - left]:
                a += 1
            after = after[a - left :]
            n = len(after)
            while a < b and n and source[key][b - 1] == after[n - 1]:
                n -= 1
                b -= 1
            if _BAD_CHAR.search(after[:n]):
                raise ValueError(f"{key} 替换内容不能新增换行、制表符或其他控制字符")
            if a != b or n:
                yield key, a, b, after[:n], a > left
        if _NUMERIC_REFERENCE.findall(original) != _NUMERIC_REFERENCE.findall(candidate):
            raise ValueError(f"{key} 修改涉及方括号中的文献编号，请保留原有引用和排版")


def _plain(data, tex):
    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
    try:
        text = data[len(bom) :].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("请先将源文件另存为 UTF-8 编码") from exc
    if "\0" in text:
        raise ValueError("源文件含空字节，请检查格式和编码")
    if text.count("\n") + text.count("\r") - text.count("\r\n") > 200_000:
        raise ValueError("源文件超过 20 万行，请分章处理")
    # Capturing the separators keeps even mixed line endings byte-identical.
    pieces = re.split(r"(\r\n?|\n)", text)
    blocks = [
        {"id": f"L{i}", "location": f"第 {i} 行", "text": line}
        for i, line in enumerate(pieces[::2], 1)
        if line.strip()
    ]
    source = {block["id"]: block["text"] for block in blocks}
    signatures = []
    state = _INITIAL
    for i, line in enumerate(pieces[::2]):
        state, locked = _syntax(i, line, tex, state)
        signatures.append((state, locked))

    def process(edits, write):
        changed = {}
        for key, a, b, after, _ in _checked(source, edits):
            i = int(key[1:]) - 1
            line = changed.get(i, source[key])
            changed[i] = line[:a] + after + line[b:]
        # Match the original syntax AND outgoing multiline state. A changed
        # line can never alter how the following lines are interpreted.
        for i, value in changed.items():
            prior = signatures[i - 1][0] if i else _INITIAL
            if _syntax(i, value, tex, prior) != signatures[i]:
                raise ValueError(f"第 {i + 1} 行修改涉及公式、引用、代码或排版标记，请只选取普通正文")
        if not write or not changed:
            return data
        output = pieces.copy()
        for i, value in changed.items():
            output[2 * i] = value
        return bom + "".join(output).encode("utf-8")

    return blocks, process


_ENV = re.compile(r"\\begin\s*\{([^{}]+)\}")
_PROSE_ENVS = {
    "document",
    "abstract",
    "itemize",
    "enumerate",
    "description",
    "quote",
    "quotation",
    "center",
    "flushleft",
    "flushright",
    "figure",
    "table",
    "titlepage",
}
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
_QUOTE = re.compile(r" {0,3}> ?")
_LIST = re.compile(r" {0,3}(?:[-+*]|[0-9]{1,9}[.)]) {1,4}(?! )")
_TICKS = re.compile(r"`+")
_PREFIX = re.compile(r"\s*(?:#{1,6}\s+|>+\s*|(?:[-+*]|[0-9]+[.)])\s+|\[[^\]]+\]:)")
_COMMAND = re.compile(r"\\(?:[a-zA-Z@]+\*?|.)")
_URL = re.compile(r"(?:https?://|www\.)[^\s<>\[\]()]+")
_SPECIAL = re.compile(r"[\\$\x60\[\]{}<>*_|~#&^%]|https?://|www\.")
_INITIAL = ("", "", 0)
_PAIRS = {"}": "{", "]": "[", ")": "("}
_BRACKET = re.compile(r"\\. | [\[\](){}]", re.VERBOSE)


def _open_fence(line):
    """Remember block quote markers and list continuation widths separately."""
    if "~~~" not in line and "```" not in line:
        return None
    line = line.expandtabs(4)
    containers = []
    pos = 0
    while True:
        if quote := _QUOTE.match(line, pos):
            containers.append(None)
            pos = quote.end()
        elif item := _LIST.match(line, pos):
            containers.append(item.end() - pos)
            pos = item.end()
        else:
            marker = _FENCE.match(line, pos)
            if not marker or (marker[1][0] == "`" and "`" in line[marker.end() :]):
                return None
            return marker[1], tuple(containers)


def _fence_content(line, containers):
    """A missing container ends its fence before the new paragraph starts."""
    line = line.expandtabs(4)
    pos = 0
    for width in containers:
        if width is None:
            quote = _QUOTE.match(line, pos)
            if not quote:
                return None
            pos = quote.end()
        elif line.startswith(" " * width, pos):
            pos += width
        elif not line[pos:].strip():
            return ""
        else:
            return None
    return line[pos:]


def _closing(line, start, end, depth, tex):
    """Scan a protected span, including nested braces or link destinations."""
    if depth:
        opening = _PAIRS[end]
        for token in _BRACKET.finditer(line, start):
            if token[0] == opening:
                depth += 1
            elif token[0] == end:
                depth -= 1
                if not depth:
                    return token.end(), 0
        return -1, depth
    if not tex and end.startswith("`"):
        # A longer run is literal code, not a closer followed by a new opener.
        for token in _TICKS.finditer(line, start):
            if token.end() - token.start() == len(end):
                return token.end(), 0
        return -1, 0
    pos = line.find(end, start)
    if end in ("$", "$$"):
        while pos != -1:
            cursor = pos
            while cursor > start and line[cursor - 1] == "\\":
                cursor -= 1
            if (pos - cursor) % 2 == 0:
                break
            pos = line.find(end, pos + 1)
    return (pos + len(end) if pos != -1 else -1), 0


def _syntax(i, line, tex, state):
    """Conservative syntax fingerprint, deliberately not a TeX/Markdown renderer."""
    fence, end, depth = state
    if not tex and end == "---":
        # YAML ends on a delimiter line, never on dashes inside a scalar.
        return (_INITIAL if line.rstrip() in ("---", "...") else state), [line]
    if fence:
        marker, containers = fence
        content = _fence_content(line, containers)
        if content is not None:
            closer = _FENCE.fullmatch(content.rstrip())
            closed = closer and closer[1].startswith(marker)
            return (_INITIAL if closed else state), [line]
        state = _INITIAL
        fence = ""
    locked = []
    pos = 0
    if not tex and not end:
        if opening := _open_fence(line):
            return (opening, "", 0), [line]
        if i == 0 and line.strip() == "---":
            return ("", "---", 0), [line]
        if line.startswith(("    ", "\t")) or re.match(r"\s*(?:[-=*]{3,}|\[[^\]]+\]:.*)\s*$", line):
            return state, [line]
        if prefix := _PREFIX.match(line):
            pos = prefix.end()
            locked.append(prefix[0])
    while pos < len(line):
        if end:
            stop, depth = _closing(line, pos, end, depth, tex)
            if stop == -1:
                locked.append(line[pos:])
                break
            locked.append(line[pos:stop])
            if end == "]" and not tex and line.startswith("(", stop):
                pos, end, depth = stop + 1, ")", 1
                locked.append("(")
            else:
                pos, end = stop, ""
            continue
        marker = _SPECIAL.search(line, pos)
        if not marker:
            break
        start = marker.start()
        pos = marker.end()
        char = line[start]
        if tex and char == "%":
            locked.append(line[start:])
            break
        if char == "\\":
            env = _ENV.match(line, start)
            command = _COMMAND.match(line, start)
            if env and env[1] not in _PROSE_ENVS:
                pos = env.end()
                end = r"\end{" + env[1] + "}"
            elif command:
                pos = command.end()
                if command[0] in {r"\verb", r"\verb*"} and pos < len(line):
                    end = line[pos]
                    pos += 1
                    locked.append(line[start:pos])
                    continue
                end = {r"\[": r"\]", r"\(": r"\)"}.get(command[0], "")
        elif char == "$" or (char == "`" and not tex):
            while pos < len(line) and line[pos] == char:
                pos += 1
            end = line[start:pos]
        elif char in "[{":
            depth = 1
            end = "]" if char == "[" else "}"
            if char == "[" and not tex and line[pos - 2 : pos - 1] == "!":
                start -= 1
        elif char == "<" and not tex:
            if line.startswith("<!--", start):
                end = "-->"
            elif pos < len(line) and (line[pos].isalpha() or line[pos] in "/!?"):
                end = ">"
        elif url := _URL.match(line, start):
            pos = url.end()
        elif not tex and char in "%^&":
            continue
        locked.append(line[start:pos])
    return (fence, end, depth), locked


_MAIN = "word/document.xml"
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_MAX_PARTS = 4096
_MAX_XML = 16 * 1024**2
_MAX_TOTAL = 128 * 1024**2


def _open_xml(archive):
    seen = set()
    total = 0
    for item in archive.infolist():
        path = item.filename.casefold()
        if (
            path in seen
            or item.orig_filename != item.filename
            or "\\" in path
            or path.startswith("/")
            or ".." in path.split("/")
        ):
            raise ValueError("DOCX 压缩包包含重复或异常路径")
        seen.add(path)
        if path.startswith("_xmlsignatures/") or path.endswith("vbaproject.bin"):
            raise ValueError("请另存为无签名、无宏的 DOCX 副本")
        if item.flag_bits & 1 or item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise ValueError("不支持加密或特殊压缩方式的 DOCX")
        total += item.file_size
        if total > _MAX_TOTAL or (
            item.file_size > 1024**2 and item.file_size > 512 * item.compress_size
        ):
            raise ValueError("DOCX 解压体积或压缩比过大，请拆分文档")
    if _MAIN not in archive.namelist():
        raise ValueError("DOCX 缺少 word/document.xml 正文")
    if archive.getinfo(_MAIN).file_size > _MAX_XML:
        raise ValueError("DOCX 正文 XML 过大，请拆分文档")
    xml = archive.read(_MAIN)
    if b"<!DOCTYPE" in xml or b"\0" in xml or xml.count(b"<") > 800_000:
        raise ValueError("DOCX 正文包含不支持的 XML 声明、编码或过多节点")
    parser = ET.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, collect_ids=False)
    root = ET.fromstring(xml, parser)
    info = root.getroottree().docinfo
    if info.doctype or info.encoding.upper().replace("-", "") != "UTF8":
        raise ValueError("仅支持不含 DTD 的 UTF-8 Word 正文")
    if root.tag != _W + "document" or len(root.findall(_W + "body")) != 1:
        raise ValueError("无法识别 DOCX 正文结构，请另存为常规 Word 文档")
    return xml, root


@dataclass
class _Run:
    node: ET._Element
    start: int
    end: int
    group: int


# These markers occupy space in the reviewer's view but have no editable w:t.
_MARKERS = {
    _W + "tab": "\t",
    _W + "br": "\n",
    _W + "cr": "\n",
    _W + "footnoteReference": "〔脚注〕",
    _W + "endnoteReference": "〔尾注〕",
    _W + "drawing": "〔图〕",
    _W + "object": "〔对象〕",
    _W + "pict": "〔图〕",
    _W + "noBreakHyphen": "\u2011",
    _M + "oMath": "〔公式〕",
}


def _readonly(element):
    """Show the visible text, excluding layout settings and embedded stories."""
    if element.tag in {_W + "rPr", _W + "pPr", _W + "del", _W + "moveFrom", _W + "txbxContent"}:
        return
    if element.tag in _MARKERS or element.tag in {_W + "t", _W + "fldChar"}:
        yield element
        return
    for child in element:
        yield from _readonly(child)


def _paragraphs(root):
    """Only direct body paragraphs. Field results may span several paragraphs."""
    blocks, runs = [], {}
    depth = 0
    for number, para in enumerate(root.find(_W + "body").iterchildren(_W + "p"), 1):
        key = f"P{number}"
        pieces, spans = [], []
        offset = group = 0
        previous_style = None
        for child in para:
            if child.tag == _W + "pPr":
                continue
            normal = child.tag == _W + "r"
            props = child.find(_W + "rPr") if normal else None
            style = ET.tostring(props, with_tail=False) if props is not None else b""
            if not normal or style != previous_style:
                group += 1
            previous_style = style
            if props is not None:
                char_style = props.find(_W + "rStyle")
                if (
                    (
                        char_style is not None
                        and char_style.get(_W + "val", "").casefold()
                        in {"hyperlink", "citation", "footnotereference", "endnotereference"}
                    )
                    or props.find(_W + "rPrChange") is not None
                    or props.find(_W + "vanish") is not None
                ):
                    normal = False
                    group += 1

            for element in child if normal else [child]:
                if normal and element.tag == _W + "rPr":
                    continue
                if normal and not depth and element.tag == _W + "t" and not len(element):
                    text = element.text or ""
                    if text:
                        spans.append(_Run(element, offset, offset + len(text), group))
                        pieces.append(text)
                        offset += len(text)
                    continue
                # Links, tracked insertions, complex fields and content controls
                # are visible for review but never converted into editable runs.
                group += 1
                for part in _readonly(element):
                    if part.tag == _W + "fldChar":
                        kind = part.get(_W + "fldCharType")
                        if kind == "begin":
                            depth += 1
                        elif kind == "end":
                            depth = max(0, depth - 1)
                    text = part.text if part.tag == _W + "t" else _MARKERS.get(part.tag)
                    if text:
                        pieces.append(text)
                        offset += len(text)
        text = "".join(pieces)
        if text.strip():
            blocks.append({"id": key, "location": f"第 {number} 段", "text": text})
            runs[key] = spans
    return blocks, runs


def _change_runs(runs, edits):
    touched = {}
    for key, a, b, after, at_left in edits:
        # A pure insertion left by trimming common text inherits the format
        # of its anchor character, never that of an adjacent citation.
        left = a - 1 if a == b and at_left else a
        right = b + 1 if a == b and not at_left else b
        selected = [r for r in runs[key] if r.end > left and r.start < right]
        if (
            not selected
            or selected[0].start > left
            or selected[-1].end < right
            or selected[0].group != selected[-1].group
        ):
            raise ValueError(f"{key} 修改涉及字段、公式、链接或跨越不同格式，请缩小到同格式的普通文字")
        for i, run in enumerate(selected):
            original = touched.get(run.node, run.node.text or "")
            prefix = original[: max(0, a - run.start)]
            suffix = original[max(0, b - run.start) :]
            touched[run.node] = prefix + (after if i == 0 else "") + suffix
    return touched


def _text_ranges(xml, root):
    """Locate text bytes once, so untouched Word XML never needs serialization."""
    texts = iter(root.iter(_W + "t"))
    tag = _W[1:] + "t"
    parser = expat.ParserCreate(namespace_separator="}")
    spans = {}
    active = None

    def start(name, attrs):
        nonlocal active
        if name == tag:
            node = next(texts, None)
            if node is None or active is not None:
                raise ValueError("Word 文字节点结构异常")
            active = (node, parser.CurrentByteIndex)

    def finish(name):
        nonlocal active
        if name == tag and active is not None:
            node, begin = active
            spans[node] = (begin, parser.CurrentByteIndex)
            active = None

    parser.StartElementHandler = start
    parser.EndElementHandler = finish
    parser.Parse(xml, True)
    if next(texts, None) is not None:
        raise ValueError("无法核对 Word 文字节点，请重新保存文档")
    return spans


def _encoded_text(xml, span, node, value):
    begin, stop = span
    # Only a nonempty, plain text element can be selected. Reject unusual
    # lexical forms if their contents cannot be isolated unambiguously.
    opening = xml[begin : xml.index(b">", begin, stop) + 1]
    if b"<" in xml[begin + len(opening) : stop] or opening.count(b'"') % 2 or opening.count(b"'") % 2:
        raise ValueError("Word 文字节点包含复杂 XML，请缩小修改范围")
    if value != value.strip() and node.get(_SPACE) != "preserve":
        if node.get(_SPACE) is not None:
            raise ValueError("该 Word 文字节点有特殊空格设置，请避开首尾空白")
        opening = opening[:-1] + b' xml:space="preserve">'
    return begin, stop, opening + escape(value, {"\r": "&#13;"}).encode("utf-8")


def _word(data):
    # Bound the central directory before zipfile allocates per-entry objects.
    if len(data) > _MAX_TOTAL or data.count(b"PK\x01\x02") > _MAX_PARTS:
        raise ValueError("DOCX 压缩包过大或部件过多，请拆分文档")
    with _archive(data) as archive:
        xml, root = _open_xml(archive)
        blocks, runs = _paragraphs(root)
        spans = _text_ranges(xml, root)
    source = {block["id"]: block["text"] for block in blocks}

    def process(edits, write):
        changed = _change_runs(runs, _checked(source, edits))
        patches = [_encoded_text(xml, spans[node], node, value) for node, value in changed.items()]
        if not write or not patches:
            return data
        parts = []
        cursor = 0
        for begin, end, value in sorted(patches):
            parts.extend([xml[cursor:begin], value])
            cursor = end
        parts.append(xml[cursor:])
        patched = b"".join(parts)
        result = BytesIO()
        with _archive(data) as archive, zipfile.ZipFile(result, "w") as out:
            out.comment = archive.comment
            for item in archive.infolist():
                value = patched if item.filename == _MAIN else archive.read(item)
                out.writestr(copy(item), value)
        return result.getvalue()

    return blocks, process
