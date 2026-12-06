#!/usr/bin/env python3
"""A small, dependency-free Markdown to HTML converter.

The program reads Markdown from stdin and writes HTML to stdout.  It is
deliberately implemented without any Markdown library so the conversion and
the output formatting are fully under our control.

Output formatting rules (from AGENT.md):

* every HTML element starts on a new line;
* nested elements are indented with one tab per level; and
* a nested element whose complete HTML is shorter than 32 characters may be
  kept on its parent's line.
"""

from __future__ import annotations

import html
import re
import sys
from dataclasses import dataclass, field
from typing import Iterable


# ---------------------------------------------------------------------------
# Document model
# ---------------------------------------------------------------------------


@dataclass
class Text:
    """A run of plain text."""

    text: str


@dataclass
class Element:
    """An HTML element."""

    tag: str
    children: list["Text | Element"] = field(default_factory=list)
    attrs: dict[str, str] = field(default_factory=dict)


# Elements that are allowed to live inside a line of text.  Everything else
# is treated as a block element and always starts on its own line.
INLINE_TAGS = {
    "a",
    "br",
    "code",
    "del",
    "em",
    "img",
    "span",
    "strong",
}

VOID_TAGS = {"br", "hr", "img"}

SHORT_ELEMENT_LIMIT = 32


# ---------------------------------------------------------------------------
# HTML serialisation
# ---------------------------------------------------------------------------


def _escape_text(value: str) -> str:
    return html.escape(value, quote=False)


def _attrs_to_string(attrs: dict[str, str]) -> str:
    return "".join(
        f' {name}="{html.escape(str(value), quote=True)}"'
        for name, value in attrs.items()
    )


def _open_tag(node: Element) -> str:
    return f"<{node.tag}{_attrs_to_string(node.attrs)}>"


def _close_tag(node: Element) -> str:
    return f"</{node.tag}>"


def compact(node: "Text | Element") -> str:
    """Return the complete HTML for *node* on a single logical line."""

    if isinstance(node, Text):
        return _escape_text(node.text)

    attrs = _attrs_to_string(node.attrs)
    if node.tag in VOID_TAGS:
        return f"<{node.tag}{attrs}>"

    if node.tag == "pre":
        # Code blocks are rendered specially, but this fallback keeps the
        # compact serialiser total.
        body = "".join(compact(child) for child in node.children)
        return f"<pre>{body}</pre>"

    body = "".join(compact(child) for child in node.children)
    return f"<{node.tag}{attrs}>{body}</{node.tag}>"


def _element_children(node: Element) -> list[Element]:
    return [child for child in node.children if isinstance(child, Element)]


def _is_short_inline(node: Element) -> bool:
    """Whether *node* may be written inline according to rule 3."""

    if node.tag not in INLINE_TAGS:
        return False
    rendered = compact(node)
    return "\n" not in rendered and len(rendered) < SHORT_ELEMENT_LIMIT


def _can_render_compact(node: Element) -> bool:
    """Return True when an element's whole body can stay on one line."""

    if node.tag == "pre":
        return False

    children = _element_children(node)
    if not children:
        # A leaf (for example a long paragraph or list item) is one object,
        # so it only has to start on a new line; its text may be any length.
        return True

    return all(_is_short_inline(child) for child in children)


def _indent(depth: int) -> str:
    return "\t" * depth


def _render_pre(node: Element, depth: int) -> list[str]:
    """Render a fenced/indented code block.

    The code text itself must not be indented or otherwise changed, so the
    inner <code> element starts on a new line but is not given leading
    whitespace.
    """

    code_node = next(
        (child for child in node.children if isinstance(child, Element)),
        None,
    )
    if code_node is None:
        return [_indent(depth) + "<pre></pre>"]

    code = "".join(
        child.text for child in code_node.children if isinstance(child, Text)
    )
    code_open = _open_tag(code_node)
    code_close = _close_tag(code_node)

    return [
        _indent(depth) + "<pre>",
        f"{code_open}{_escape_text(code)}{code_close}",
        _indent(depth) + "</pre>",
    ]


def render(node: Element, depth: int = 0) -> list[str]:
    """Render *node* as a list of output lines."""

    if node.tag == "pre":
        return _render_pre(node, depth)

    prefix = _indent(depth)

    if _can_render_compact(node):
        return [prefix + compact(node)]

    lines: list[str] = []
    current = prefix + _open_tag(node)

    def flush() -> None:
        nonlocal current
        if current.strip():
            lines.append(current.rstrip())
        current = ""

    for child in node.children:
        if isinstance(child, Text):
            value = child.text.replace("\n", " ")
            if not value:
                continue
            if not current.strip():
                value = value.lstrip()
                if not value:
                    continue
                current = _indent(depth + 1) + _escape_text(value)
            else:
                current += _escape_text(value)
        elif _is_short_inline(child):
            current += compact(child)
        else:
            flush()
            child_lines = render(child, depth + 1)
            if child.tag in INLINE_TAGS and len(child_lines) == 1:
                # A long inline element starts on a new line, but text after
                # it may continue on that same line.
                current = child_lines[0]
            else:
                lines.extend(child_lines)
                current = _indent(depth + 1)

    if current.strip():
        lines.append(current.rstrip() + _close_tag(node))
    else:
        lines.append(prefix + _close_tag(node))

    return lines


# ---------------------------------------------------------------------------
# Inline Markdown parsing
# ---------------------------------------------------------------------------

BR_SENTINEL = "\x00"

_AUTOLINK_RE = re.compile(r"<((?:https?|ftp)://[^ <>\n]+)>")
_EMAIL_AUTOLINK_RE = re.compile(r"<(mailto:[^ <>\n]+|[^ <>\n@]+@[^ <>\n@]+)>")
_ESCAPABLE = set("\\`*_{}[]()#+-.!>~|")


def _find_matching_bracket(text: str, start: int) -> int:
    """Return the index of the ']' matching text[start] == '['."""

    depth = 0
    i = start
    while i < len(text):
        char = text[i]
        if char == "\\" and i + 1 < len(text):
            i += 2
            continue
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _unescape(value: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(value):
        if value[i] == "\\" and i + 1 < len(value) and value[i + 1] in _ESCAPABLE:
            out.append(value[i + 1])
            i += 2
        else:
            out.append(value[i])
            i += 1
    return "".join(out)


def _plain_text(node: "Text | Element") -> str:
    if isinstance(node, Text):
        return node.text
    if node.tag == "br":
        return " "
    if node.tag == "img":
        return node.attrs.get("alt", "")
    return "".join(_plain_text(child) for child in node.children)


def _parse_link_or_image(
    text: str, index: int
) -> tuple[Element, int] | None:
    is_image = text.startswith("![", index)
    bracket_start = index + 1 if is_image else index

    bracket_end = _find_matching_bracket(text, bracket_start)
    if bracket_end == -1 or bracket_end + 1 >= len(text):
        return None
    if text[bracket_end + 1] != "(":
        return None

    label = text[bracket_start + 1 : bracket_end]
    i = bracket_end + 2
    while i < len(text) and text[i] in " \t\n":
        i += 1

    if i < len(text) and text[i] == "<":
        url_end = text.find(">", i + 1)
        if url_end == -1:
            return None
        url = text[i + 1 : url_end]
        i = url_end + 1
    else:
        url_start = i
        paren_depth = 0
        while i < len(text):
            char = text[i]
            if char == "\\" and i + 1 < len(text):
                i += 2
                continue
            if char == "(":
                paren_depth += 1
            elif char == ")":
                if paren_depth == 0:
                    break
                paren_depth -= 1
            elif char in " \t\n" and paren_depth == 0:
                break
            i += 1
        url = text[url_start:i]

    while i < len(text) and text[i] in " \t\n":
        i += 1

    title = ""
    if i < len(text) and text[i] in "\"'(":
        quote = text[i]
        closing = ")" if quote == "(" else quote
        title_end = text.find(closing, i + 1)
        if title_end == -1:
            return None
        title = text[i + 1 : title_end]
        i = title_end + 1
        while i < len(text) and text[i] in " \t\n":
            i += 1

    if i >= len(text) or text[i] != ")":
        return None
    i += 1

    url = _unescape(url)
    if is_image:
        attrs = {"src": url, "alt": _unescape(_plain_text_from_markdown(label))}
        if title:
            attrs["title"] = title
        return Element("img", attrs=attrs), i

    attrs = {"href": url}
    if title:
        attrs["title"] = title
    return Element("a", parse_inline(label), attrs=attrs), i


def _plain_text_from_markdown(value: str) -> str:
    return _plain_text(Element("span", parse_inline(value)))


def _is_escaped(text: str, index: int) -> bool:
    backslashes = 0
    index -= 1
    while index >= 0 and text[index] == "\\":
        backslashes += 1
        index -= 1
    return backslashes % 2 == 1


def _find_emphasis_close(text: str, start: int, delimiter: str) -> int:
    i = start
    while True:
        i = text.find(delimiter, i)
        if i == -1:
            return -1
        if _is_escaped(text, i):
            i += 1
            continue
        if len(delimiter) == 1:
            before = text[i - 1] if i > 0 else ""
            after = text[i + 1] if i + 1 < len(text) else ""
            if before == delimiter or after == delimiter:
                i += 1
                continue
        return i


def parse_inline(text: str) -> list["Text | Element"]:
    """Parse inline Markdown into a list of text and element nodes."""

    nodes: list["Text | Element"] = []
    buffer: list[str] = []
    i = 0

    def flush() -> None:
        if buffer:
            nodes.append(Text("".join(buffer)))
            buffer.clear()

    while i < len(text):
        char = text[i]

        if char == "\\":
            if i + 1 < len(text) and text[i + 1] in _ESCAPABLE:
                buffer.append(text[i + 1])
                i += 2
            else:
                buffer.append(char)
                i += 1
            continue

        if char == "`":
            run_length = 1
            while i + run_length < len(text) and text[i + run_length] == "`":
                run_length += 1
            fence = "`" * run_length
            close = text.find(fence, i + run_length)
            if close != -1:
                flush()
                code = text[i + run_length : close].replace("\n", " ")
                if (
                    code.startswith(" ")
                    and code.endswith(" ")
                    and code.strip()
                ):
                    code = code[1:-1]
                nodes.append(Element("code", [Text(code)]))
                i = close + run_length
                continue
            buffer.append(fence)
            i += run_length
            continue

        if text.startswith("![", i):
            parsed = _parse_link_or_image(text, i)
            if parsed is not None:
                flush()
                node, i = parsed
                nodes.append(node)
                continue

        if char == "[":
            parsed = _parse_link_or_image(text, i)
            if parsed is not None:
                flush()
                node, i = parsed
                nodes.append(node)
                continue

        if text.startswith("***", i) or text.startswith("___", i):
            delimiter = text[i : i + 3]
            close = _find_emphasis_close(text, i + 3, delimiter)
            if close != -1 and close > i + 3:
                flush()
                inner = parse_inline(text[i + 3 : close])
                nodes.append(Element("strong", [Element("em", inner)]))
                i = close + 3
                continue

        if text.startswith("**", i) or text.startswith("__", i):
            delimiter = text[i : i + 2]
            close = _find_emphasis_close(text, i + 2, delimiter)
            if close != -1 and close > i + 2:
                flush()
                nodes.append(Element("strong", parse_inline(text[i + 2 : close])))
                i = close + 2
                continue

        if text.startswith("~~", i):
            close = _find_emphasis_close(text, i + 2, "~~")
            if close != -1 and close > i + 2:
                flush()
                nodes.append(Element("del", parse_inline(text[i + 2 : close])))
                i = close + 2
                continue

        if char in "*_":
            # Underscores inside a word are literal, as in CommonMark.
            if (
                char == "_"
                and i > 0
                and i + 1 < len(text)
                and text[i - 1].isalnum()
                and text[i + 1].isalnum()
            ):
                buffer.append(char)
                i += 1
                continue
            close = _find_emphasis_close(text, i + 1, char)
            if close != -1 and close > i + 1:
                flush()
                nodes.append(Element("em", parse_inline(text[i + 1 : close])))
                i = close + 1
                continue

        if char == "<":
            match = _AUTOLINK_RE.match(text, i)
            if match is not None:
                flush()
                url = match.group(1)
                nodes.append(Element("a", [Text(url)], attrs={"href": url}))
                i = match.end()
                continue

            match = _EMAIL_AUTOLINK_RE.match(text, i)
            if match is not None:
                flush()
                address = match.group(1)
                href = address if address.startswith("mailto:") else f"mailto:{address}"
                label = address.removeprefix("mailto:")
                nodes.append(Element("a", [Text(label)], attrs={"href": href}))
                i = match.end()
                continue

        if char == BR_SENTINEL:
            flush()
            nodes.append(Element("br"))
            i += 1
            continue

        buffer.append(char)
        i += 1

    flush()
    return nodes


# ---------------------------------------------------------------------------
# Block Markdown parsing
# ---------------------------------------------------------------------------

_ATX_HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*(.*)$")
_HR_RE = re.compile(
    r"^ {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$"
)
_BLOCKQUOTE_RE = re.compile(r"^ {0,3}>[ \t]?(.*)$")
_UL_RE = re.compile(r"^([ \t]*)([-+*])([ \t]+)(.*)$")
_OL_RE = re.compile(r"^([ \t]*)(\d{1,9})([.)])([ \t]+)(.*)$")
_SETEXT_RE = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
_INDENTED_CODE_RE = re.compile(r"^(?: {4}|\t)")
_TABLE_SEPARATOR_RE = re.compile(
    r"^ {0,3}\|?[ \t]*:?-{3,}:?[ \t]*(?:\|[ \t]*:?-{3,}:?[ \t]*)+\|?[ \t]*$"
)


def _indent_width(value: str) -> int:
    """Return the width, in columns, of leading whitespace in *value*."""

    columns = 0
    for char in value:
        if char == " ":
            columns += 1
        elif char == "\t":
            columns += 4 - (columns % 4)
        else:
            break
    return columns


def _strip_indent(line: str, width: int) -> str:
    """Remove up to *width* columns of leading whitespace from *line*."""

    columns = 0
    index = 0
    while index < len(line) and columns < width:
        if line[index] == " ":
            columns += 1
        elif line[index] == "\t":
            columns += 4
        else:
            break
        index += 1
    return line[index:]


def _match_list_item(line: str) -> dict[str, object] | None:
    match = _UL_RE.match(line)
    if match is not None:
        leading, marker, spacing, content = match.groups()
        return {
            "ordered": False,
            "leading": leading,
            "marker": marker,
            "base": _indent_width(leading),
            "content_indent": len((leading + marker + spacing).expandtabs(4)),
            "content": content,
            "number": 1,
            "delimiter": marker,
        }

    match = _OL_RE.match(line)
    if match is not None:
        leading, number, delimiter, spacing, content = match.groups()
        return {
            "ordered": True,
            "leading": leading,
            "marker": number + delimiter,
            "base": _indent_width(leading),
            "content_indent": len(
                (leading + number + delimiter + spacing).expandtabs(4)
            ),
            "content": content,
            "number": int(number),
            "delimiter": delimiter,
        }

    return None


def _is_block_start(line: str) -> bool:
    if not line.strip():
        return True
    return bool(
        _FENCE_RE.match(line)
        or _ATX_HEADING_RE.match(line)
        or _HR_RE.match(line)
        or _BLOCKQUOTE_RE.match(line)
        or _match_list_item(line)
        or _INDENTED_CODE_RE.match(line)
    )


def _paragraph_text(lines: Iterable[str]) -> str:
    parts: list[str] = []
    lines = list(lines)
    for index, line in enumerate(lines):
        hard_break = line.endswith("  ") or line.rstrip().endswith("\\")
        if hard_break:
            text = line.rstrip()
            if text.endswith("\\"):
                text = text[:-1]
            parts.append(text)
            if index < len(lines) - 1:
                parts.append(BR_SENTINEL)
        else:
            parts.append(line.strip())
            if index < len(lines) - 1:
                parts.append(" ")
    return "".join(parts).strip()


def _make_code_block(code: str, info: str = "") -> Element:
    attrs: dict[str, str] = {}
    language = info.split()[0] if info.strip() else ""
    if language:
        attrs["class"] = f"language-{language}"
    return Element(
        "pre",
        [Element("code", [Text(code)], attrs=attrs)],
    )


def _parse_fenced_code(
    lines: list[str], index: int
) -> tuple[Element, int]:
    match = _FENCE_RE.match(lines[index])
    assert match is not None
    fence = match.group(1)
    info = match.group(2)
    fence_char = fence[0]
    fence_length = len(fence)
    close_re = re.compile(
        rf"^ {{0,3}}{re.escape(fence_char)}{{{fence_length},}}[ \t]*$"
    )

    index += 1
    content: list[str] = []
    while index < len(lines):
        if close_re.match(lines[index]):
            index += 1
            break
        content.append(lines[index])
        index += 1

    return _make_code_block("\n".join(content), info), index


def _parse_blockquote(lines: list[str], index: int) -> tuple[Element, int]:
    inner: list[str] = []

    while index < len(lines):
        match = _BLOCKQUOTE_RE.match(lines[index])
        if match is not None:
            inner.append(match.group(1))
            index += 1
            continue

        if not lines[index].strip():
            lookahead = index + 1
            while lookahead < len(lines) and not lines[lookahead].strip():
                lookahead += 1
            if lookahead < len(lines) and _BLOCKQUOTE_RE.match(lines[lookahead]):
                inner.append("")
                index += 1
                continue
            break

        # Lazy continuation lines belong to the quote as long as they do not
        # start a different kind of block.
        if inner and not _is_block_start(lines[index]):
            inner.append(lines[index])
            index += 1
            continue

        break

    return Element("blockquote", parse_blocks(inner)), index


def _parse_list(lines: list[str], index: int) -> tuple[Element, int]:
    first = _match_list_item(lines[index])
    assert first is not None
    ordered = bool(first["ordered"])
    base = int(first["base"])
    delimiter = str(first["delimiter"])
    start_number = int(first["number"]) if ordered else 1

    items: list[Element] = []

    while index < len(lines):
        item = _match_list_item(lines[index])
        if (
            item is None
            or bool(item["ordered"]) != ordered
            or int(item["base"]) != base
            or str(item["delimiter"]) != delimiter
        ):
            break

        content_indent = int(item["content_indent"])
        item_lines = [str(item["content"])]
        index += 1
        saw_blank = False

        while index < len(lines):
            line = lines[index]
            if not line.strip():
                item_lines.append("")
                saw_blank = True
                index += 1
                continue

            if _indent_width(line) <= base:
                # Markdown allows a paragraph inside a list item to continue
                # without indentation, as long as no blank line intervened.
                if (
                    not saw_blank
                    and item_lines
                    and item_lines[-1].strip()
                    and not _is_block_start(line)
                ):
                    item_lines.append(line.strip())
                    index += 1
                    continue
                break

            item_lines.append(_strip_indent(line, content_indent))
            saw_blank = False
            index += 1

        while item_lines and not item_lines[-1].strip():
            item_lines.pop()

        blocks = parse_blocks(item_lines)
        is_tight = not any(not line.strip() for line in item_lines)
        if is_tight:
            # Tight list item: unwrap paragraphs so the item is a compact
            # <li>text</li> (or <li>text<ul>...</ul></li>) where possible.
            children: list["Text | Element"] = []
            for block in blocks:
                if block.tag == "p":
                    children.extend(block.children)
                else:
                    children.append(block)
        elif len(blocks) == 1 and blocks[0].tag == "p":
            children = blocks[0].children
        else:
            children = blocks

        items.append(Element("li", children))

    attrs: dict[str, str] = {}
    if ordered and start_number != 1:
        attrs["start"] = str(start_number)

    return Element("ol" if ordered else "ul", items, attrs=attrs), index


def _parse_indented_code(
    lines: list[str], index: int
) -> tuple[Element, int]:
    content: list[str] = []
    while index < len(lines):
        line = lines[index]
        if not line.strip():
            content.append("")
            index += 1
            continue
        if not _INDENTED_CODE_RE.match(line):
            break
        content.append(_strip_indent(line, 4))
        index += 1

    while content and not content[-1].strip():
        content.pop()

    return _make_code_block("\n".join(content)), index


def _split_table_row(line: str) -> list[str]:
    value = line.strip()
    if value.startswith("|"):
        value = value[1:]
    if value.endswith("|") and not value.endswith("\\|"):
        value = value[:-1]
    cells = re.split(r"(?<!\\)\|", value)
    return [cell.strip().replace("\\|", "|") for cell in cells]


def _parse_table(
    lines: list[str], index: int
) -> tuple[Element, int] | None:
    header = _split_table_row(lines[index])
    separators = _split_table_row(lines[index + 1])
    if len(header) != len(separators):
        return None
    if not all(re.fullmatch(r":?-{3,}:?", cell.strip()) for cell in separators):
        return None

    alignments: list[str | None] = []
    for cell in separators:
        cell = cell.strip()
        if cell.startswith(":") and cell.endswith(":"):
            alignments.append("center")
        elif cell.endswith(":"):
            alignments.append("right")
        elif cell.startswith(":"):
            alignments.append("left")
        else:
            alignments.append(None)

    def make_row(cells: list[str], cell_tag: str) -> Element:
        cells = (cells + [""] * len(header))[: len(header)]
        children: list[Element] = []
        for cell, alignment in zip(cells, alignments):
            attrs = {"align": alignment} if alignment else {}
            children.append(
                Element(cell_tag, parse_inline(cell), attrs=attrs)
            )
        return Element("tr", children)

    header_row = make_row(header, "th")
    index += 2
    rows: list[Element] = []
    while index < len(lines):
        line = lines[index]
        if not line.strip() or "|" not in line:
            break
        rows.append(make_row(_split_table_row(line), "td"))
        index += 1

    table = Element(
        "table",
        [
            Element("thead", [header_row]),
            Element("tbody", rows),
        ],
    )
    return table, index


def parse_blocks(lines: list[str]) -> list[Element]:
    """Parse block-level Markdown into a list of elements."""

    blocks: list[Element] = []
    index = 0

    while index < len(lines):
        line = lines[index]

        if not line.strip():
            index += 1
            continue

        if _FENCE_RE.match(line):
            block, index = _parse_fenced_code(lines, index)
            blocks.append(block)
            continue

        match = _ATX_HEADING_RE.match(line)
        if match is not None:
            level = len(match.group(1))
            content = (match.group(2) or "").strip()
            content = re.sub(r"[ \t]+#+[ \t]*$", "", content).strip()
            blocks.append(
                Element(f"h{level}", parse_inline(content))
            )
            index += 1
            continue

        if _HR_RE.match(line):
            blocks.append(Element("hr"))
            index += 1
            continue

        if _BLOCKQUOTE_RE.match(line):
            block, index = _parse_blockquote(lines, index)
            blocks.append(block)
            continue

        if _match_list_item(line) is not None:
            block, index = _parse_list(lines, index)
            blocks.append(block)
            continue

        if _INDENTED_CODE_RE.match(line):
            block, index = _parse_indented_code(lines, index)
            blocks.append(block)
            continue

        if (
            index + 1 < len(lines)
            and "|" in line
            and _TABLE_SEPARATOR_RE.match(lines[index + 1])
        ):
            parsed_table = _parse_table(lines, index)
            if parsed_table is not None:
                block, index = parsed_table
                blocks.append(block)
                continue

        if index + 1 < len(lines) and _SETEXT_RE.match(lines[index + 1]):
            underline = _SETEXT_RE.match(lines[index + 1])
            assert underline is not None
            level = 1 if underline.group(1).startswith("=") else 2
            blocks.append(
                Element(f"h{level}", parse_inline(line.strip()))
            )
            index += 2
            continue

        paragraph: list[str] = []
        while index < len(lines):
            current = lines[index]
            if not current.strip():
                break
            if paragraph and _is_block_start(current):
                break
            paragraph.append(current)
            index += 1

        text = _paragraph_text(paragraph)
        if text:
            blocks.append(Element("p", parse_inline(text)))

    return blocks


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def markdown_to_html(source: str) -> str:
    """Convert *source* Markdown to formatted HTML."""

    source = source.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    lines = source.split("\n")

    # A Markdown document ending in a newline produces one unnecessary empty
    # last line; block parsing would ignore it anyway, but dropping it keeps
    # the input handling explicit.
    if lines and lines[-1] == "":
        lines.pop()

    blocks = parse_blocks(lines)
    output: list[str] = []
    for block in blocks:
        output.extend(render(block, 0))

    return "\n".join(output) + ("\n" if output else "")


def main() -> int:
    source = sys.stdin.read()
    sys.stdout.write(markdown_to_html(source))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
