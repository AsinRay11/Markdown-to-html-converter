#!/usr/bin/env python3
"""A small Markdown to HTML converter.

Reads Markdown from stdin and writes formatted HTML to stdout.

The output formatting rules (see AGENT.md) are:

* every HTML element starts on a new line;
* nested elements are indented with one tab per nesting level;
* an element's text starts on a new line and is indented as well;
* the inline elements b, strong, i, em, mark, small, del, ins, sub and sup
  are kept on the same line as the surrounding text;
* lines longer than 80 characters are wrapped (with a plain newline) at the
  last space before the 80 character limit.

No third party Markdown/HTML library is used.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

# ---------------------------------------------------------------------------
# Block level node types
# ---------------------------------------------------------------------------


@dataclass
class Heading:
    level: int
    text: str


@dataclass
class Paragraph:
    text: str


@dataclass
class CodeBlock:
    language: str
    lines: List[str]


@dataclass
class BlockQuote:
    blocks: List[object]


@dataclass
class HorizontalRule:
    pass


@dataclass
class ListItem:
    checkbox: Optional[bool]  # None = no checkbox, else checked state
    blocks: List[object]


@dataclass
class ListBlock:
    ordered: bool
    items: List[ListItem] = field(default_factory=list)


@dataclass
class Table:
    headers: List[str]
    rows: List[List[str]]


# ---------------------------------------------------------------------------
# Regular expressions
# ---------------------------------------------------------------------------

FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*([^\s`~]*)\s*$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
HR_RE = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")
QUOTE_RE = re.compile(r"^\s*>\s?(.*)$")
ITEM_RE = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
TASK_RE = re.compile(r"^\[([ xX])\]\s+(.*)$")
TABLE_CELL_DELIM_RE = re.compile(r"^:?-{1,}:?$")

INLINE_PATTERNS = [
    (
        re.compile(
            r"(</?(?:b|strong|i|em|mark|small|del|ins|sub|sup|code|a|span|"
            r"input|br|img)(?:\s[^<>]*)?/?>)",
            re.IGNORECASE,
        ),
        "raw",
    ),
    (re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)"), "img"),
    (re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)"), "a"),
    (re.compile(r"\*\*(.+?)\*\*"), "strong"),
    (re.compile(r"__(.+?)__"), "strong"),
    (re.compile(r"~~(.+?)~~"), "del"),
    (re.compile(r"==(.+?)=="), "mark"),
    (re.compile(r"\+\+(.+?)\+\+"), "ins"),
    (re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)"), "em"),
    (re.compile(r"(?<!\w)_(?!_)(.+?)(?<!_)_(?!\w)"), "em"),
    (re.compile(r"\^(.+?)\^"), "sup"),
    (re.compile(r"(?<!~)~(?![~])(.+?)(?<!~)~(?!~)"), "sub"),
    (re.compile(r"`([^`]+)`"), "code"),
]


# ---------------------------------------------------------------------------
# Escaping and inline parsing
# ---------------------------------------------------------------------------


def escape_text(text: str) -> str:
    """Escape characters that are special in HTML."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _render_inline_match(kind: str, groups: Tuple[str, ...]) -> str:
    if kind == "raw":
        return groups[0]
    if kind == "img":
        alt, src = groups
        return '<img src="%s" alt="%s">' % (
            escape_text(src),
            escape_text(alt),
        )
    if kind == "a":
        label, href = groups
        return '<a href="%s">%s</a>' % (
            escape_text(href),
            parse_inline(label),
        )
    if kind == "code":
        return "<code>%s</code>" % escape_text(groups[0])
    tag = kind
    return "<%s>%s</%s>" % (tag, parse_inline(groups[0]), tag)


def parse_inline(text: str) -> str:
    """Convert inline Markdown into an HTML string."""
    result: List[str] = []
    pos = 0
    length = len(text)
    while pos < length:
        best = None  # (start, end, kind, groups)
        for pattern, kind in INLINE_PATTERNS:
            match = pattern.search(text, pos)
            if match is None:
                continue
            if best is None or match.start() < best[0]:
                best = (match.start(), match.end(), kind, match.groups())
        if best is None:
            result.append(escape_text(text[pos:]))
            break
        start, end, kind, groups = best
        if start > pos:
            result.append(escape_text(text[pos:start]))
        result.append(_render_inline_match(kind, groups))
        pos = end
    return "".join(result)


# ---------------------------------------------------------------------------
# 80 character wrapping
# ---------------------------------------------------------------------------


def _break_once(text: str, width: int) -> Tuple[str, Optional[str]]:
    """Break *text* once at the last space before *width* visible chars.

    Returns ``(line, rest)``.  ``rest`` is ``None`` when no break is needed.
    HTML tags do not count towards the visible length.
    """
    visible = 0
    last_space = -1
    in_tag = False
    for index, char in enumerate(text):
        if char == "<":
            in_tag = True
            continue
        if char == ">":
            in_tag = False
            continue
        if in_tag:
            continue
        visible += 1
        if char == " ":
            last_space = index
        if visible > width and last_space != -1:
            return text[:last_space].rstrip(), text[last_space + 1:]
    return text, None


def wrap_line(text: str, width: int = 80) -> List[str]:
    """Wrap a rendered inline line at spaces so lines stay within *width*."""
    lines: List[str] = []
    current = text
    while True:
        line, rest = _break_once(current, width)
        lines.append(line)
        if rest is None:
            break
        current = rest
    return lines


# ---------------------------------------------------------------------------
# Block parsing
# ---------------------------------------------------------------------------


def _indent_width(whitespace: str) -> int:
    return len(whitespace.expandtabs(4))


def _is_blank(line: str) -> bool:
    return not line.strip()


def _split_table_row(line: str) -> List[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [cell.strip() for cell in line.split("|")]


def _is_table_delimiter(line: str) -> bool:
    cells = _split_table_row(line)
    if not cells:
        return False
    return all(TABLE_CELL_DELIM_RE.match(cell) is not None for cell in cells)


def _is_table_start(lines: List[str], index: int) -> bool:
    if index + 1 >= len(lines):
        return False
    header = lines[index]
    delimiter = lines[index + 1]
    if "|" not in header:
        return False
    if not _is_table_delimiter(delimiter):
        return False
    return len(_split_table_row(header)) == len(_split_table_row(delimiter))


def _starts_block(lines: List[str], index: int) -> bool:
    line = lines[index]
    if _is_blank(line):
        return True
    if FENCE_RE.match(line):
        return True
    if HEADING_RE.match(line):
        return True
    if HR_RE.match(line):
        return True
    if QUOTE_RE.match(line):
        return True
    if ITEM_RE.match(line):
        return True
    if _is_table_start(lines, index):
        return True
    return False


def parse_blocks(lines: List[str]) -> List[object]:
    """Parse a list of source lines into block level nodes."""
    blocks: List[object] = []
    i = 0
    total = len(lines)

    while i < total:
        line = lines[i]

        if _is_blank(line):
            i += 1
            continue

        # Fenced code block
        fence = FENCE_RE.match(line)
        if fence:
            marker = fence.group(1)
            language = fence.group(2)
            code_lines: List[str] = []
            i += 1
            while i < total:
                closing = re.match(r"^\s*" + re.escape(marker[0]) + r"{%d,}\s*$"
                                   % len(marker), lines[i])
                if closing:
                    i += 1
                    break
                code_lines.append(lines[i])
                i += 1
            blocks.append(CodeBlock(language, code_lines))
            continue

        # ATX heading
        heading = HEADING_RE.match(line)
        if heading:
            blocks.append(Heading(len(heading.group(1)), heading.group(2)))
            i += 1
            continue

        # Horizontal rule
        if HR_RE.match(line):
            blocks.append(HorizontalRule())
            i += 1
            continue

        # Block quote
        if QUOTE_RE.match(line):
            quote_lines: List[str] = []
            while i < total:
                quote_match = QUOTE_RE.match(lines[i])
                if quote_match is None:
                    break
                quote_lines.append(quote_match.group(1))
                i += 1
            blocks.append(BlockQuote(parse_blocks(quote_lines)))
            continue

        # Table
        if _is_table_start(lines, i):
            headers = _split_table_row(line)
            i += 2  # skip header and delimiter row
            rows: List[List[str]] = []
            while i < total and "|" in lines[i] and not _is_blank(lines[i]):
                rows.append(_split_table_row(lines[i]))
                i += 1
            blocks.append(Table(headers, rows))
            continue

        # List
        item_match = ITEM_RE.match(line)
        if item_match:
            block, i = _parse_list(lines, i)
            blocks.append(block)
            continue

        # Paragraph
        paragraph_lines = [line.strip()]
        i += 1
        while i < total and not _starts_block(lines, i):
            paragraph_lines.append(lines[i].strip())
            i += 1
        blocks.append(Paragraph(" ".join(paragraph_lines)))

    return blocks


def _parse_list(lines: List[str], start: int) -> Tuple[ListBlock, int]:
    """Parse a (possibly nested) list beginning at *start*."""
    first = ITEM_RE.match(lines[start])
    assert first is not None
    base_indent = _indent_width(first.group(1))
    ordered = first.group(2)[0].isdigit()
    items: List[ListItem] = []
    i = start
    total = len(lines)

    while i < total:
        match = ITEM_RE.match(lines[i])
        if match is None:
            break
        indent = _indent_width(match.group(1))
        if indent != base_indent:
            break
        marker = match.group(2)
        if marker[0].isdigit() != ordered:
            break

        content_column = indent + len(marker) + 1
        item_lines: List[str] = [match.group(3)]
        i += 1

        # Collect the remaining lines that belong to this item.
        while i < total:
            line = lines[i]
            if _is_blank(line):
                # A blank line only ends the item if what follows is not part
                # of the list.
                look = i + 1
                while look < total and _is_blank(lines[look]):
                    look += 1
                if look >= total:
                    i = look
                    break
                next_match = ITEM_RE.match(lines[look])
                next_leading = len(lines[look]) - len(lines[look].lstrip())
                if next_match is not None and _indent_width(
                    next_match.group(1)
                ) == base_indent:
                    i = look
                    break
                if next_leading > base_indent:
                    item_lines.append("")
                    i += 1
                    continue
                i = look
                break

            next_match = ITEM_RE.match(line)
            if next_match is not None:
                next_indent = _indent_width(next_match.group(1))
                if next_indent > indent:
                    # Nested list - keep it as part of this item.
                    item_lines.append(line[content_column:]
                                      if len(line) >= content_column else line.strip())
                    i += 1
                    continue
                break

            leading = len(line) - len(line.lstrip())
            if leading > base_indent:
                # Continuation of the item's content.
                item_lines.append(line[content_column:]
                                  if len(line) >= content_column else line.strip())
                i += 1
                continue
            break

        checkbox: Optional[bool] = None
        task = TASK_RE.match(item_lines[0].strip())
        if task:
            checkbox = task.group(1).lower() == "x"
            item_lines[0] = task.group(2)

        items.append(ListItem(checkbox, parse_blocks(item_lines)))

    return ListBlock(ordered, items), i


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

INLINE_TAGS = {
    "b",
    "strong",
    "i",
    "em",
    "mark",
    "small",
    "del",
    "ins",
    "sub",
    "sup",
    "code",
    "a",
}


class Renderer:
    def __init__(self) -> None:
        self.lines: List[str] = []

    def emit(self, depth: int, text: str) -> None:
        self.lines.append("\t" * depth + text)

    def render(self, blocks: List[object]) -> str:
        self.render_blocks(blocks, 0)
        if not self.lines:
            return ""
        return "\n".join(self.lines) + "\n"

    def render_blocks(self, blocks: List[object], depth: int) -> None:
        for block in blocks:
            self.render_block(block, depth)

    def render_inline(self, text: str, depth: int) -> None:
        html = parse_inline(text)
        if html == "":
            return
        for line in wrap_line(html):
            self.emit(depth, line)

    def render_block(self, block: object, depth: int) -> None:
        if isinstance(block, Heading):
            self.emit(depth, "<h%d>" % block.level)
            self.render_inline(block.text, depth + 1)
            self.emit(depth, "</h%d>" % block.level)
        elif isinstance(block, Paragraph):
            self.emit(depth, "<p>")
            self.render_inline(block.text, depth + 1)
            self.emit(depth, "</p>")
        elif isinstance(block, CodeBlock):
            self.emit(depth, "<pre>")
            self.emit(depth + 1, "<code>")
            for code_line in block.lines:
                self.emit(depth + 2, escape_text(code_line))
            self.emit(depth + 1, "</code>")
            self.emit(depth, "</pre>")
        elif isinstance(block, BlockQuote):
            self.emit(depth, "<blockquote>")
            self.render_blocks(block.blocks, depth + 1)
            self.emit(depth, "</blockquote>")
        elif isinstance(block, HorizontalRule):
            self.emit(depth, "<hr>")
        elif isinstance(block, ListBlock):
            tag = "ol" if block.ordered else "ul"
            self.emit(depth, "<%s>" % tag)
            for item in block.items:
                self.render_list_item(item, depth + 1)
            self.emit(depth, "</%s>" % tag)
        elif isinstance(block, Table):
            self.render_table(block, depth)

    def render_list_item(self, item: ListItem, depth: int) -> None:
        self.emit(depth, "<li>")
        if item.checkbox is not None:
            attributes = "checked disabled" if item.checkbox else "disabled"
            self.emit(depth + 1, '<input type="checkbox" %s>' % attributes)

        remaining = item.blocks
        if remaining and isinstance(remaining[0], Paragraph):
            # The first paragraph is the list item's own text; it belongs
            # directly to the <li> instead of being wrapped in a <p>.
            self.render_inline(remaining[0].text, depth + 1)
            remaining = remaining[1:]
        self.render_blocks(remaining, depth + 1)
        self.emit(depth, "</li>")

    def render_table(self, table: Table, depth: int) -> None:
        self.emit(depth, "<table>")
        self.emit(depth + 1, "<thead>")
        self.emit(depth + 2, "<tr>")
        for header in table.headers:
            self.emit(depth + 3, "<th>")
            self.render_inline(header, depth + 4)
            self.emit(depth + 3, "</th>")
        self.emit(depth + 2, "</tr>")
        self.emit(depth + 1, "</thead>")
        if table.rows:
            self.emit(depth + 1, "<tbody>")
            for row in table.rows:
                self.emit(depth + 2, "<tr>")
                for cell in row:
                    self.emit(depth + 3, "<td>")
                    self.render_inline(cell, depth + 4)
                    self.emit(depth + 3, "</td>")
                self.emit(depth + 2, "</tr>")
            self.emit(depth + 1, "</tbody>")
        self.emit(depth, "</table>")


# ---------------------------------------------------------------------------
# Public API / CLI
# ---------------------------------------------------------------------------


def convert(markdown: str) -> str:
    lines = markdown.splitlines()
    blocks = parse_blocks(lines)
    return Renderer().render(blocks)


def main() -> None:
    data = sys.stdin.read()
    sys.stdout.write(convert(data))


if __name__ == "__main__":
    main()
