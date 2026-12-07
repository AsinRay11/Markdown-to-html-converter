#!/usr/bin/env python3
"""Convert Markdown read from stdin to an HTML fragment on stdout.

This is a small, dependency-free Markdown implementation.  It intentionally
follows the output layout requested in AGENT.md:

* every HTML element starts on a line of its own,
* nested elements are indented with one tab per nesting level,
* the text belonging to an element also starts on an indented line,
* only a fixed set of inline elements are kept on the surrounding text line,
* long text rows are wrapped with a plain newline at 80 visible characters,
* table cells are always centred and never wrapped in thead/tbody,
* task-list checkboxes are read-only and use a fixed attribute order,
* footnotes use the ``[^name]`` syntax.
"""

from __future__ import annotations

import html as html_lib
import re
import sys
from typing import Dict, List, Optional, Tuple

TAB = "\t"
LINE_LIMIT = 80

# Marker used internally to represent a hard line break.  NUL cannot normally
# occur in Markdown input, so it is safe as an internal sentinel.
BR_TOKEN = "\x00BR\x00"

# Elements which are allowed to stay on the text line (rule 6 in AGENT.md).
INLINE_TAGS = {
    "b", "strong", "i", "em", "mark", "small", "del", "ins", "sub", "sup",
    "code", "a",
}

# Additional harmless raw HTML tags which may be passed through.  Everything
# else (notably <script>) is escaped as ordinary text.
RAW_SAFE_TAGS = INLINE_TAGS | {
    "abbr", "cite", "kbd", "q", "s", "span", "time", "u", "var",
}

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}


# ---------------------------------------------------------------------------
# Escaping helpers
# ---------------------------------------------------------------------------


def escape_text(value: str) -> str:
    return html_lib.escape(value, quote=False)


def escape_attr(value: str) -> str:
    return html_lib.escape(value, quote=True)


def indent(depth: int) -> str:
    return TAB * depth


# ---------------------------------------------------------------------------
# Inline model
# ---------------------------------------------------------------------------


class TextSegment:
    """A run of plain text inside a paragraph-like block."""

    __slots__ = ("value",)

    def __init__(self, value: str) -> None:
        self.value = value


class InlineSegment:
    """An inline element which must not be split across output lines."""

    __slots__ = ("html",)

    def __init__(self, html: str) -> None:
        self.html = html


class BlockSegment:
    """An object which is not inline and therefore gets its own line."""

    __slots__ = ("html",)

    def __init__(self, html: str) -> None:
        self.html = html


class Context:
    """Document-wide state, mostly for footnotes."""

    def __init__(self, definitions: Dict[str, str]) -> None:
        self.definitions = definitions
        self.numbers: Dict[str, int] = {}
        self.order: List[str] = []

    def reference(self, name: str) -> int:
        if name not in self.numbers:
            self.numbers[name] = len(self.numbers) + 1
            self.order.append(name)
        return self.numbers[name]


# ---------------------------------------------------------------------------
# Inline parsing
# ---------------------------------------------------------------------------

AUTOLINK_RE = re.compile(r"<((?:https?|ftp|mailto):[^ <>]+)>", re.I)
EMAIL_RE = re.compile(r"<([^ <>@]+@[^ <>@]+)>")
RAW_TAG_RE = re.compile(r"<([A-Za-z][A-Za-z0-9-]*)((?:\s[^<>]*?)?)(/?)>")


def find_matching(source: str, start: int, opening: str, closing: str) -> int:
    """Return the index of the matching *closing* character, or -1."""

    depth = 1
    i = start
    n = len(source)
    while i < n:
        if source[i] == "\\":
            i += 2
            continue
        if source[i] == opening:
            depth += 1
        elif source[i] == closing:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def find_delimiter(source: str, start: int, delimiter: str) -> int:
    """Find the next unescaped *delimiter*, or -1."""

    i = start
    n = len(source)
    while i <= n - len(delimiter):
        if source[i] == "\\":
            i += 2
            continue
        if source.startswith(delimiter, i):
            return i
        i += 1
    return -1


def _boundary_before(source: str, index: int) -> bool:
    return index == 0 or not source[index - 1].isalnum()


def _boundary_after(source: str, index: int) -> bool:
    return index >= len(source) or not source[index].isalnum()


def _make_delimited(
    source: str,
    start: int,
    delimiter: str,
    open_html: str,
    close_html: str,
    ctx: Context,
    underscore: bool = False,
) -> Optional[Tuple[InlineSegment, int]]:
    content_start = start + len(delimiter)
    if content_start >= len(source) or source[content_start].isspace():
        return None
    if underscore and not _boundary_before(source, start):
        return None

    end = find_delimiter(source, content_start, delimiter)
    if end == -1 or end == content_start:
        return None
    if source[end - 1].isspace():
        return None
    after = end + len(delimiter)
    if underscore and not _boundary_after(source, after):
        return None

    inner = source[content_start:end]
    children = parse_inline(inner, ctx)
    html = open_html + serialize_inline(children) + close_html
    return InlineSegment(html), after


def parse_code_span(source: str, start: int, ctx: Context) -> Optional[Tuple[InlineSegment, int]]:
    match = re.match(r"`+", source[start:])
    if match is None:
        return None
    ticks = match.group(0)
    end = source.find(ticks, start + len(ticks))
    if end == -1:
        return None
    content = source[start + len(ticks):end]
    content = re.sub(r"\s*\n\s*", " ", content)
    if (
        len(content) >= 2
        and content.startswith(" ")
        and content.endswith(" ")
        and content.strip()
    ):
        content = content[1:-1]
    return InlineSegment("<code>" + escape_text(content) + "</code>"), end + len(ticks)


def parse_link_or_image(
    source: str, start: int, ctx: Context, image: bool
) -> Optional[Tuple[object, int]]:
    label_start = start + (2 if image else 1)
    close_label = find_matching(source, label_start, "[", "]")
    if close_label == -1:
        return None
    if close_label + 1 >= len(source) or source[close_label + 1] != "(":
        return None

    close_target = find_matching(source, close_label + 2, "(", ")")
    if close_target == -1:
        return None

    label = source[label_start:close_label]
    target = source[close_label + 2:close_target]
    url, title = split_link_target(target)

    if image:
        children = parse_inline(label, ctx)
        alt = plain_text(children)
        html = '<img src="{}" alt="{}"'.format(escape_attr(url), escape_attr(alt))
        if title:
            html += ' title="{}"'.format(escape_attr(title))
        html += ">"
        return BlockSegment(html), close_target + 1

    children = parse_inline(label, ctx)
    html = '<a href="{}"'.format(escape_attr(url))
    if title:
        html += ' title="{}"'.format(escape_attr(title))
    html += ">" + serialize_inline(children) + "</a>"
    return InlineSegment(html), close_target + 1


def split_link_target(target: str) -> Tuple[str, str]:
    target = target.strip()
    if not target:
        return "", ""

    if target.startswith("<"):
        end = target.find(">")
        if end != -1:
            url = target[1:end]
            remainder = target[end + 1:].strip()
            title = ""
            if remainder:
                title = remainder.strip("\"'")
            return url, title

    match = re.match(r"^(\S+?)(?:\s+[\"'(](.*?)[\"')])?$", target, re.S)
    if match is None:
        return target, ""
    return match.group(1), (match.group(2) or "")


def parse_angle(source: str, start: int, ctx: Context) -> Optional[Tuple[object, int]]:
    match = AUTOLINK_RE.match(source, start)
    if match is not None:
        url = match.group(1)
        html = '<a href="{}">{}</a>'.format(escape_attr(url), escape_text(url))
        return InlineSegment(html), match.end()

    match = EMAIL_RE.match(source, start)
    if match is not None:
        address = match.group(1)
        html = '<a href="mailto:{}">{}</a>'.format(
            escape_attr(address), escape_text(address)
        )
        return InlineSegment(html), match.end()

    match = RAW_TAG_RE.match(source, start)
    if match is None:
        return None

    tag = match.group(1).lower()
    if tag not in RAW_SAFE_TAGS and tag not in VOID_TAGS:
        return None

    raw_open = match.group(0)
    self_closing = bool(match.group(3))
    if tag in VOID_TAGS or self_closing:
        segment = InlineSegment(raw_open) if tag in INLINE_TAGS else BlockSegment(raw_open)
        return segment, match.end()

    closing_re = re.compile(r"</" + re.escape(tag) + r"\s*>", re.I)
    closing = closing_re.search(source, match.end())
    if closing is None:
        return None

    inner = source[match.end():closing.start()]
    children = parse_inline(inner, ctx)
    html = raw_open + serialize_inline(children) + closing.group(0)
    segment = InlineSegment(html) if tag in INLINE_TAGS else BlockSegment(html)
    return segment, closing.end()


def parse_emphasis(source: str, start: int, ctx: Context) -> Optional[Tuple[InlineSegment, int]]:
    # Strong + emphasis (***text*** and ___text___).
    for delimiter in ("***", "___"):
        if source.startswith(delimiter, start):
            result = _make_delimited(
                source, start, delimiter,
                "<strong><em>", "</em></strong>", ctx,
                underscore=delimiter.startswith("_"),
            )
            if result is not None:
                return result

    for delimiter in ("**", "__"):
        if source.startswith(delimiter, start):
            result = _make_delimited(
                source, start, delimiter,
                "<strong>", "</strong>", ctx,
                underscore=delimiter.startswith("_"),
            )
            if result is not None:
                return result

    simple = (
        ("~~", "<del>", "</del>"),
        ("==", "<mark>", "</mark>"),
        ("++", "<ins>", "</ins>"),
        ("^^", "<ins>", "</ins>"),
        ("--", "<small>", "</small>"),
    )
    for delimiter, open_html, close_html in simple:
        if source.startswith(delimiter, start):
            result = _make_delimited(
                source, start, delimiter, open_html, close_html, ctx
            )
            if result is not None:
                return result

    char = source[start]
    if char == "*":
        return _make_delimited(source, start, "*", "<em>", "</em>", ctx)
    if char == "_":
        if start > 0 and source[start - 1] == "_":
            return None
        return _make_delimited(
            source, start, "_", "<em>", "</em>", ctx, underscore=True
        )
    if char == "~" and not source.startswith("~~", start):
        return _make_delimited(source, start, "~", "<sub>", "</sub>", ctx)
    if char == "^" and not source.startswith("^^", start):
        return _make_delimited(source, start, "^", "<sup>", "</sup>", ctx)
    return None


def parse_inline(source: str, ctx: Context) -> List[object]:
    segments: List[object] = []
    buffer: List[str] = []

    def flush() -> None:
        if buffer:
            segments.append(TextSegment("".join(buffer)))
            buffer.clear()

    i = 0
    n = len(source)

    while i < n:
        if source.startswith(BR_TOKEN, i):
            flush()
            segments.append(BlockSegment("<br>"))
            i += len(BR_TOKEN)
            continue

        char = source[i]

        # Backslash escapes.
        if char == "\\":
            if i + 1 < n:
                buffer.append(source[i + 1])
                i += 2
            else:
                buffer.append("\\")
                i += 1
            continue

        if char == "`":
            result = parse_code_span(source, i, ctx)
            if result is not None:
                flush()
                segments.append(result[0])
                i = result[1]
            else:
                buffer.append(char)
                i += 1
            continue

        if source.startswith("![", i):
            result = parse_link_or_image(source, i, ctx, image=True)
            if result is not None:
                flush()
                segments.append(result[0])
                i = result[1]
            else:
                buffer.append(char)
                i += 1
            continue

        if source.startswith("[^", i):
            close = source.find("]", i + 2)
            if close != -1 and close > i + 2:
                name = source[i + 2:close]
                number = ctx.reference(name)
                html = '<sup><a href="#{}">[{}]</a></sup>'.format(
                    escape_attr(name), number
                )
                flush()
                segments.append(InlineSegment(html))
                i = close + 1
                continue

        if char == "[":
            result = parse_link_or_image(source, i, ctx, image=False)
            if result is not None:
                flush()
                segments.append(result[0])
                i = result[1]
            else:
                buffer.append(char)
                i += 1
            continue

        if char == "<":
            result = parse_angle(source, i, ctx)
            if result is not None:
                flush()
                segments.append(result[0])
                i = result[1]
            else:
                buffer.append(char)
                i += 1
            continue

        if char in "*_~=+-^":
            result = parse_emphasis(source, i, ctx)
            if result is not None:
                flush()
                segments.append(result[0])
                i = result[1]
                continue

        buffer.append(char)
        i += 1

    flush()
    return segments


def serialize_inline(segments: List[object]) -> str:
    parts: List[str] = []
    for segment in segments:
        if isinstance(segment, TextSegment):
            parts.append(escape_text(segment.value))
        elif isinstance(segment, InlineSegment):
            parts.append(segment.html)
        elif isinstance(segment, BlockSegment):
            parts.append(segment.html)
    return "".join(parts)


def plain_text(segments: List[object]) -> str:
    parts: List[str] = []
    for segment in segments:
        if isinstance(segment, TextSegment):
            parts.append(segment.value)
        elif isinstance(segment, InlineSegment):
            parts.append(re.sub(r"<[^>]*>", "", segment.html))
        elif isinstance(segment, BlockSegment):
            parts.append(re.sub(r"<[^>]*>", "", segment.html))
    return html_lib.unescape("".join(parts))


# ---------------------------------------------------------------------------
# Text layout / 80 character wrapping
# ---------------------------------------------------------------------------

TAG_RE = re.compile(r"<[^>]*>")


def visible_length(value: str) -> int:
    """Count characters excluding whitespace, indentation and HTML tags."""

    text = html_lib.unescape(TAG_RE.sub("", value))
    return sum(1 for char in text if not char.isspace())


def emit_inline(lines: List[str], depth: int, source: str, ctx: Context) -> None:
    """Lay out an inline fragment at *depth*, wrapping long rows."""

    segments = parse_inline(source, ctx)
    start_line_count = len(lines)

    # Build "chunks": groups of text/inline markup that have no breakable
    # whitespace between them (for example ``A<sup>..</sup>.`` must stay
    # together).  Chunks are separated by white space in the source.
    chunks: List[Tuple[str, str, int]] = []
    current: List[str] = []
    pending_space = False

    def flush_chunk() -> None:
        if current:
            html = "".join(current)
            chunks.append(("inline", html, visible_length(html)))
            current.clear()

    for segment in segments:
        if isinstance(segment, TextSegment):
            for part in re.split(r"(\s+)", segment.value):
                if not part:
                    continue
                if part.isspace():
                    if current:
                        pending_space = True
                    continue
                if pending_space and current:
                    flush_chunk()
                pending_space = False
                current.append(escape_text(part))
        elif isinstance(segment, InlineSegment):
            if pending_space and current:
                flush_chunk()
            pending_space = False
            current.append(segment.html)
        elif isinstance(segment, BlockSegment):
            flush_chunk()
            pending_space = False
            chunks.append(("block", segment.html, 0))

    flush_chunk()

    # Greedily fill output rows and wrap at the last breakable space before
    # the 80 visible-character limit is exceeded.
    row: List[str] = []
    row_length = 0

    def flush_row() -> None:
        nonlocal row_length
        if row:
            lines.append(indent(depth) + " ".join(row))
            row.clear()
            row_length = 0

    for kind, html, length in chunks:
        if kind == "block":
            flush_row()
            lines.append(indent(depth) + html)
            continue
        if row and row_length + length > LINE_LIMIT:
            flush_row()
        row.append(html)
        row_length += length

    flush_row()

    # An empty paragraph/cell still gets its own empty text row.
    if len(lines) == start_line_count:
        lines.append(indent(depth))


def join_paragraph(lines: List[str]) -> str:
    """Join paragraph source lines, preserving explicit hard breaks."""

    parts: List[str] = []
    last = len(lines) - 1
    for index, raw in enumerate(lines):
        stripped = raw.strip()
        hard_break = bool(re.search(r"[ \t]{2,}$", raw))

        trailing_slashes = re.search(r"\\+$", stripped)
        if trailing_slashes is not None and len(trailing_slashes.group(0)) % 2 == 1:
            hard_break = True
            stripped = stripped[:-1].rstrip()

        parts.append(stripped)
        if index != last:
            parts.append(BR_TOKEN if hard_break else " ")
    return "".join(parts)


# ---------------------------------------------------------------------------
# Block parsing
# ---------------------------------------------------------------------------

FENCE_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")
ATX_RE = re.compile(r"^( {0,3})(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
SETEXT_RE = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
HR_RE = re.compile(r"^ {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$")
BLOCKQUOTE_RE = re.compile(r"^ {0,3}>")
ITEM_RE = re.compile(r"^([ \t]*)([*+-]|\d{1,9}[.)])([ \t]+|$)(.*)$")
TABLE_SEPARATOR_CELL_RE = re.compile(r"^:?-+:?$")
FOOTNOTE_DEF_RE = re.compile(r"^ {0,3}\[\^([^\]]+)\]:[ \t]?(.*)$")
CHECKBOX_RE = re.compile(r"^\[([ xX])\](?:[ \t]+(.*))?$")


def leading_columns(line: str) -> int:
    prefix = line[:len(line) - len(line.lstrip(" \t"))]
    return len(prefix.expandtabs(4))


def remove_columns(line: str, columns: int) -> str:
    consumed = 0
    index = 0
    while index < len(line) and consumed < columns and line[index] in " \t":
        if line[index] == "\t":
            consumed += 4 - (consumed % 4)
        else:
            consumed += 1
        index += 1
    return line[index:]


def is_indented_code(line: str) -> bool:
    return leading_columns(line) >= 4


def split_table_row(line: str) -> List[str]:
    value = line.strip()
    if value.startswith("|"):
        value = value[1:]
    if value.endswith("|") and not value.endswith("\\|"):
        value = value[:-1]

    cells: List[str] = []
    current: List[str] = []
    i = 0
    while i < len(value):
        if value[i] == "\\" and i + 1 < len(value) and value[i + 1] == "|":
            current.append("|")
            i += 2
        elif value[i] == "|":
            cells.append("".join(current).strip())
            current = []
            i += 1
        else:
            current.append(value[i])
            i += 1
    cells.append("".join(current).strip())
    return cells


def is_table_start(lines: List[str], index: int) -> bool:
    if index + 1 >= len(lines):
        return False
    header = lines[index]
    separator = lines[index + 1]
    if "|" not in header and "|" not in separator:
        return False

    cells = split_table_row(separator)
    if not cells:
        return False
    for cell in cells:
        compact = cell.replace(" ", "").replace("\t", "")
        if not TABLE_SEPARATOR_CELL_RE.match(compact):
            return False
    return True


def atx_heading(line: str) -> Optional[Tuple[int, str]]:
    match = ATX_RE.match(line)
    if match is None:
        return None
    if match.group(3) is None and not re.match(r"^ {0,3}#{1,6}[ \t]*$", line):
        return None
    level = len(match.group(2))
    text = (match.group(3) or "").strip()
    text = re.sub(r"[ \t]+#+[ \t]*$", "", text).strip()
    return level, text


def is_block_start(lines: List[str], index: int) -> bool:
    line = lines[index]
    if not line.strip():
        return True
    if FENCE_RE.match(line):
        return True
    if atx_heading(line) is not None:
        return True
    if HR_RE.match(line):
        return True
    if BLOCKQUOTE_RE.match(line):
        return True
    if ITEM_RE.match(line):
        return True
    if is_table_start(lines, index):
        return True
    return False


def is_setext_heading(lines: List[str], index: int) -> bool:
    if index + 1 >= len(lines):
        return False
    if not lines[index].strip():
        return False
    if SETEXT_RE.match(lines[index + 1]) is None:
        return False
    return not is_block_start(lines, index)


def parse_blocks(lines: List[str]) -> List[dict]:
    blocks: List[dict] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]

        if not line.strip():
            i += 1
            continue

        # Fenced code block.
        fence = FENCE_RE.match(line)
        if fence is not None:
            fence_char = fence.group(2)[0]
            fence_length = len(fence.group(2))
            i += 1
            code_lines: List[str] = []
            while i < n:
                stripped = lines[i].strip()
                if (
                    len(stripped) >= fence_length
                    and all(char == fence_char for char in stripped)
                ):
                    i += 1
                    break
                code_lines.append(lines[i])
                i += 1
            blocks.append({"type": "code", "lines": code_lines})
            continue

        # Indented code block.
        if is_indented_code(line):
            code_lines = []
            while i < n:
                if not lines[i].strip():
                    code_lines.append("")
                    i += 1
                elif is_indented_code(lines[i]):
                    code_lines.append(remove_columns(lines[i], 4))
                    i += 1
                else:
                    break
            while code_lines and code_lines[-1] == "":
                code_lines.pop()
            blocks.append({"type": "code", "lines": code_lines})
            continue

        heading = atx_heading(line)
        if heading is not None:
            blocks.append({"type": "heading", "level": heading[0], "text": heading[1]})
            i += 1
            continue

        # Setext heading.
        if is_setext_heading(lines, i):
            underline = SETEXT_RE.match(lines[i + 1])
            level = 1 if underline.group(1).startswith("=") else 2
            blocks.append(
                {"type": "heading", "level": level, "text": line.strip()}
            )
            i += 2
            continue

        if HR_RE.match(line):
            blocks.append({"type": "hr"})
            i += 1
            continue

        # Block quote.
        if BLOCKQUOTE_RE.match(line):
            inner: List[str] = []
            while i < n:
                current = lines[i]
                match = re.match(r"^ {0,3}>[ \t]?(.*)$", current)
                if match is not None:
                    inner.append(match.group(1))
                    i += 1
                    continue
                if not current.strip():
                    look = i + 1
                    while look < n and not lines[look].strip():
                        look += 1
                    if look < n and BLOCKQUOTE_RE.match(lines[look]):
                        inner.append("")
                        i += 1
                        continue
                break
            blocks.append({"type": "blockquote", "blocks": parse_blocks(inner)})
            continue

        # Pipe table.
        if is_table_start(lines, i):
            header_cells = split_table_row(line)
            i += 2
            rows: List[List[str]] = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                rows.append(split_table_row(lines[i]))
                i += 1
            blocks.append(
                {"type": "table", "headers": header_cells, "rows": rows}
            )
            continue

        # List.
        if ITEM_RE.match(line):
            list_block, i = parse_list(lines, i)
            blocks.append(list_block)
            continue

        # Ordinary paragraph.
        paragraph_lines: List[str] = []
        while i < n and lines[i].strip():
            if paragraph_lines and is_block_start(lines, i):
                break
            paragraph_lines.append(lines[i])
            i += 1
        blocks.append(
            {"type": "paragraph", "text": join_paragraph(paragraph_lines)}
        )

    return blocks


def parse_list(lines: List[str], start: int) -> Tuple[dict, int]:
    first = ITEM_RE.match(lines[start])
    assert first is not None
    base_indent = leading_columns(first.group(1))
    ordered = first.group(2)[0].isdigit()
    start_number = int(re.match(r"\d+", first.group(2)).group(0)) if ordered else 1

    items: List[dict] = []
    i = start
    n = len(lines)

    while i < n:
        match = ITEM_RE.match(lines[i])
        if match is None:
            break
        if leading_columns(match.group(1)) != base_indent:
            break
        marker = match.group(2)
        if marker[0].isdigit() != ordered:
            break

        marker_indent = leading_columns(match.group(1))
        content_indent = (
            marker_indent
            + len(match.group(2))
            + len(match.group(3).expandtabs(4))
        )
        first_content = match.group(4)
        item_lines: List[str] = [first_content]
        item_has_blank = False
        i += 1

        while i < n:
            current = lines[i]

            if not current.strip():
                look = i + 1
                while look < n and not lines[look].strip():
                    look += 1
                if look >= n:
                    # A trailing newline at the end of the input is not a
                    # meaningful blank line inside the list.
                    i = look
                    break

                next_line = lines[look]
                next_item = ITEM_RE.match(next_line)
                if next_item is not None:
                    next_indent = leading_columns(next_item.group(1))
                    if next_indent <= base_indent:
                        item_has_blank = True
                        i = look
                        break
                    item_lines.append("")
                    item_has_blank = True
                    i = look
                    continue

                if leading_columns(next_line) > base_indent:
                    item_lines.append("")
                    item_has_blank = True
                    i = look
                    continue

                # A non-indented block after a blank line ends the list.  The
                # separating blank line does not make the list loose.
                i = look
                break

            next_item = ITEM_RE.match(current)
            if next_item is not None:
                next_indent = leading_columns(next_item.group(1))
                if next_indent <= base_indent:
                    break
                item_lines.append(remove_columns(current, content_indent))
                i += 1
                continue

            current_indent = leading_columns(current)
            if current_indent >= content_indent:
                item_lines.append(remove_columns(current, content_indent))
                i += 1
                continue

            if current_indent > base_indent:
                item_lines.append(remove_columns(current, content_indent))
                i += 1
                continue

            # Lazy continuation of the item's paragraph.
            if is_block_start(lines, i):
                break
            item_lines.append(current.strip())
            i += 1

        checkbox: Optional[str] = None
        if item_lines:
            checkbox_match = CHECKBOX_RE.match(item_lines[0])
            if checkbox_match is not None:
                checkbox = (
                    "checked"
                    if checkbox_match.group(1).lower() == "x"
                    else "unchecked"
                )
                item_lines[0] = checkbox_match.group(2) or ""

        while item_lines and item_lines[-1] == "":
            item_lines.pop()

        items.append(
            {
                "blocks": parse_blocks(item_lines),
                "checkbox": checkbox,
                "loose": item_has_blank,
            }
        )

    return {
        "type": "list",
        "ordered": ordered,
        "start": start_number,
        "items": items,
    }, i


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def render_blocks(blocks: List[dict], depth: int, ctx: Context) -> List[str]:
    lines: List[str] = []
    for block in blocks:
        render_block(block, depth, ctx, lines)
    return lines


def render_block(block: dict, depth: int, ctx: Context, lines: List[str]) -> None:
    kind = block["type"]

    if kind == "paragraph":
        lines.append(indent(depth) + "<p>")
        emit_inline(lines, depth + 1, block["text"], ctx)
        lines.append(indent(depth) + "</p>")
        return

    if kind == "heading":
        level = block["level"]
        lines.append(indent(depth) + "<h{}>".format(level))
        emit_inline(lines, depth + 1, block["text"], ctx)
        lines.append(indent(depth) + "</h{}>".format(level))
        return

    if kind == "hr":
        lines.append(indent(depth) + "<hr>")
        return

    if kind == "code":
        lines.append(indent(depth) + "<pre>")
        for code_line in block["lines"]:
            lines.append(indent(depth + 1) + escape_text(code_line))
        lines.append(indent(depth) + "</pre>")
        return

    if kind == "blockquote":
        lines.append(indent(depth) + "<blockquote>")
        lines.extend(render_blocks(block["blocks"], depth + 1, ctx))
        lines.append(indent(depth) + "</blockquote>")
        return

    if kind == "list":
        tag = "ol" if block["ordered"] else "ul"
        attribute = ""
        if block["ordered"] and block["start"] != 1:
            attribute = ' start="{}"'.format(block["start"])
        lines.append(indent(depth) + "<{}{}>".format(tag, attribute))

        loose = any(item["loose"] for item in block["items"])
        for item in block["items"]:
            lines.append(indent(depth + 1) + "<li>")
            content_depth = depth + 2

            if item["checkbox"] is not None:
                attributes = 'type="checkbox" disabled'
                if item["checkbox"] == "checked":
                    attributes += " checked"
                lines.append(
                    indent(content_depth) + "<input {}>".format(attributes)
                )

            for child in item["blocks"]:
                if child["type"] == "paragraph" and not loose:
                    emit_inline(lines, content_depth, child["text"], ctx)
                elif child["type"] == "paragraph":
                    lines.append(indent(content_depth) + "<p>")
                    emit_inline(lines, content_depth + 1, child["text"], ctx)
                    lines.append(indent(content_depth) + "</p>")
                else:
                    render_block(child, content_depth, ctx, lines)

            lines.append(indent(depth + 1) + "</li>")

        lines.append(indent(depth) + "</{}>".format(tag))
        return

    if kind == "table":
        lines.append(indent(depth) + "<table>")

        lines.append(indent(depth + 1) + "<tr>")
        for cell in block["headers"]:
            lines.append(indent(depth + 2) + '<th align="center">')
            emit_inline(lines, depth + 3, cell, ctx)
            lines.append(indent(depth + 2) + "</th>")
        lines.append(indent(depth + 1) + "</tr>")

        for row in block["rows"]:
            lines.append(indent(depth + 1) + "<tr>")
            for column in range(len(block["headers"])):
                cell = row[column] if column < len(row) else ""
                lines.append(indent(depth + 2) + '<td align="center">')
                emit_inline(lines, depth + 3, cell, ctx)
                lines.append(indent(depth + 2) + "</td>")
            lines.append(indent(depth + 1) + "</tr>")

        lines.append(indent(depth) + "</table>")
        return


def render_body(blocks: List[dict], ctx: Context) -> List[str]:
    lines: List[str] = []
    for block in blocks:
        render_block(block, 0, ctx, lines)
    return lines


# ---------------------------------------------------------------------------
# Footnotes
# ---------------------------------------------------------------------------


def is_fence_close(line: str, fence_char: str, fence_length: int) -> bool:
    stripped = line.strip()
    return (
        len(stripped) >= fence_length
        and all(char == fence_char for char in stripped)
    )


def extract_footnotes(lines: List[str]) -> Tuple[List[str], Dict[str, str]]:
    definitions: Dict[str, str] = {}
    body: List[str] = []
    fence_char: Optional[str] = None
    fence_length = 0

    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]

        if fence_char is not None:
            body.append(line)
            if is_fence_close(line, fence_char, fence_length):
                fence_char = None
            i += 1
            continue

        fence = FENCE_RE.match(line)
        if fence is not None:
            fence_char = fence.group(2)[0]
            fence_length = len(fence.group(2))
            body.append(line)
            i += 1
            continue

        match = FOOTNOTE_DEF_RE.match(line)
        if match is None:
            body.append(line)
            i += 1
            continue

        name = match.group(1).strip()
        parts: List[str] = []
        first = match.group(2).strip()
        if first:
            parts.append(first)
        i += 1

        while i < n:
            continuation = lines[i]
            if not continuation.strip():
                look = i + 1
                while look < n and not lines[look].strip():
                    look += 1
                if look < n and re.match(r"^( {2,}|\t)", lines[look]):
                    i = look
                    continue
                break

            if re.match(r"^( {2,}|\t)", continuation):
                parts.append(continuation.strip())
                i += 1
            else:
                break

        definitions[name] = " ".join(parts)

    return body, definitions


def render_footnotes(ctx: Context) -> List[str]:
    lines: List[str] = []
    index = 0

    while index < len(ctx.order):
        name = ctx.order[index]
        number = ctx.numbers[name]
        content = ctx.definitions.get(name, "")

        lines.append(indent(0) + '<p id="{}">'.format(escape_attr(name)))
        text = "[{}]".format(number)
        if content:
            text += " " + content
        emit_inline(lines, 1, text, ctx)
        lines.append(indent(0) + "</p>")
        index += 1

    return lines


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------


def convert(markdown: str) -> str:
    normalized = markdown.replace("\r\n", "\n").replace("\r", "\n")
    body, definitions = extract_footnotes(normalized.split("\n"))

    ctx = Context(definitions)
    blocks = parse_blocks(body)
    lines = render_body(blocks, ctx)
    lines.extend(render_footnotes(ctx))
    return "\n".join(lines)


def main() -> int:
    result = convert(sys.stdin.read())
    if result:
        sys.stdout.write(result + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
