#!/usr/bin/env python3
"""Convert a Markdown document from stdin to HTML on stdout.

The converter deliberately implements its own small Markdown parser (no
third-party Markdown library) and follows the formatting rules described in
AGENT.md:

* every HTML object starts on its own line,
* nested objects are indented with one tab per nesting level,
* text is placed on its own indented line,
* a fixed set of inline elements stays on the same line as the surrounding
  text,
* long text rows are wrapped at 80 non-whitespace characters,
* table header/data cells are centred,
* footnotes use the ``[^name]`` syntax and are emitted as numbered notes.
"""

from __future__ import annotations

import html as html_lib
import re
import sys
from typing import Dict, List, Optional, Tuple

TAB = "\t"

# ---------------------------------------------------------------------------
# Escaping helpers
# ---------------------------------------------------------------------------


def esc_text(value: str) -> str:
    """Escape text for use as HTML character data."""
    return html_lib.escape(value, quote=False)


def esc_attr(value: str) -> str:
    """Escape text for use inside a double-quoted HTML attribute."""
    return html_lib.escape(value, quote=True)


def indent(depth: int) -> str:
    return TAB * depth


# ---------------------------------------------------------------------------
# Inline parsing
# ---------------------------------------------------------------------------

INLINE_TAG_RE = re.compile(
    r"</?(?:b|strong|i|em|mark|small|del|ins|sub|sup|code|a)(?:\s[^>]*)?>",
    re.IGNORECASE,
)
LINK_RE = re.compile(r"\[([^\]]*)\]\(([^()\s]+)(?:\s+[\"']([^\"']*)[\"'])?\)")
IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^()\s]+)(?:\s+[\"']([^\"']*)[\"'])?\)")
SUP_RE = re.compile(r"\^([^\s^]+)\^")
SUB_RE = re.compile(r"~([^\s~]+)~")
TAG_RE = re.compile(r"<[^>]*>")


class Context:
    """State shared while converting one document."""

    def __init__(self, footnote_defs: Dict[str, str]) -> None:
        self.footnote_defs = footnote_defs
        self.footnote_numbers: Dict[str, int] = {}
        self.footnote_order: List[str] = []

    def footnote_number(self, name: str) -> int:
        if name not in self.footnote_numbers:
            self.footnote_numbers[name] = len(self.footnote_numbers) + 1
            self.footnote_order.append(name)
        return self.footnote_numbers[name]


def render_inline(source: str, ctx: Context) -> str:
    """Render inline Markdown to an HTML fragment.

    Inline elements are intentionally not split over several lines; this is
    what rule 6 of the specification requires.  Non-inline objects such as
    images are surrounded by newline markers so that add_text() can place
    them on a line of their own.
    """

    out: List[str] = []
    i = 0
    n = len(source)

    while i < n:
        char = source[i]

        # Backslash escapes.
        if char == "\\" and i + 1 < n:
            out.append(esc_text(source[i + 1]))
            i += 2
            continue

        # Footnote reference: [^name]
        if source.startswith("[^", i):
            close = source.find("]", i + 2)
            if close != -1:
                name = source[i + 2 : close]
                number = ctx.footnote_number(name)
                out.append(
                    '<sup><a href="#{}">[{}]</a></sup>'.format(
                        esc_attr(name), number
                    )
                )
                i = close + 1
                continue

        # Images are not in the list of inline elements, so they get a line
        # of their own.  Newline markers are turned into indented lines by
        # add_text().
        if source.startswith("![", i):
            match = IMAGE_RE.match(source, i)
            if match:
                alt, url = match.group(1), match.group(2)
                out.append(
                    '\n<img src="{}" alt="{}">\n'.format(
                        esc_attr(url), esc_attr(alt)
                    )
                )
                i = match.end()
                continue

        # Links.
        if char == "[":
            match = LINK_RE.match(source, i)
            if match:
                text, url = match.group(1), match.group(2)
                out.append(
                    '<a href="{}">{}</a>'.format(
                        esc_attr(url), render_inline(text, ctx)
                    )
                )
                i = match.end()
                continue

        # Inline code.
        if char == "`":
            close = source.find("`", i + 1)
            if close != -1:
                code = source[i + 1 : close]
                if len(code) >= 2 and code.startswith(" ") and code.endswith(" "):
                    code = code[1:-1]
                out.append("<code>{}</code>".format(esc_text(code)))
                i = close + 1
                continue

        # Strong: **text** / __text__
        if source.startswith("**", i):
            close = source.find("**", i + 2)
            if close != -1 and close > i + 2:
                out.append(
                    "<strong>{}</strong>".format(
                        render_inline(source[i + 2 : close], ctx)
                    )
                )
                i = close + 2
                continue

        if source.startswith("__", i):
            close = source.find("__", i + 2)
            if close != -1 and close > i + 2:
                out.append(
                    "<strong>{}</strong>".format(
                        render_inline(source[i + 2 : close], ctx)
                    )
                )
                i = close + 2
                continue

        # Deleted text: ~~text~~
        if source.startswith("~~", i):
            close = source.find("~~", i + 2)
            if close != -1 and close > i + 2:
                out.append(
                    "<del>{}</del>".format(
                        render_inline(source[i + 2 : close], ctx)
                    )
                )
                i = close + 2
                continue

        # Highlighted text: ==text==
        if source.startswith("==", i):
            close = source.find("==", i + 2)
            if close != -1 and close > i + 2:
                out.append(
                    "<mark>{}</mark>".format(
                        render_inline(source[i + 2 : close], ctx)
                    )
                )
                i = close + 2
                continue

        # Inserted text: ++text++
        if source.startswith("++", i):
            close = source.find("++", i + 2)
            if close != -1 and close > i + 2:
                out.append(
                    "<ins>{}</ins>".format(
                        render_inline(source[i + 2 : close], ctx)
                    )
                )
                i = close + 2
                continue

        # Emphasis: *text* / _text_
        if char == "*" and not source.startswith("**", i):
            if i + 1 < n and not source[i + 1].isspace():
                close = source.find("*", i + 1)
                if close != -1 and close > i + 1:
                    out.append(
                        "<em>{}</em>".format(
                            render_inline(source[i + 1 : close], ctx)
                        )
                    )
                    i = close + 1
                    continue

        if char == "_" and not source.startswith("__", i):
            previous_ok = i == 0 or not source[i - 1].isalnum()
            if (
                previous_ok
                and i + 1 < n
                and not source[i + 1].isspace()
            ):
                close = source.find("_", i + 1)
                if close != -1 and close > i + 1:
                    out.append(
                        "<em>{}</em>".format(
                            render_inline(source[i + 1 : close], ctx)
                        )
                    )
                    i = close + 1
                    continue

        # Superscript: ^text^
        if char == "^":
            match = SUP_RE.match(source, i)
            if match:
                out.append(
                    "<sup>{}</sup>".format(render_inline(match.group(1), ctx))
                )
                i = match.end()
                continue

        # Subscript: ~text~
        if char == "~" and not source.startswith("~~", i):
            match = SUB_RE.match(source, i)
            if match:
                out.append(
                    "<sub>{}</sub>".format(render_inline(match.group(1), ctx))
                )
                i = match.end()
                continue

        # A small set of raw inline HTML tags is passed through unchanged so
        # that constructs such as <small>...</small> work as well.
        if char == "<":
            match = INLINE_TAG_RE.match(source, i)
            if match:
                out.append(match.group(0))
                i = match.end()
                continue

        out.append(esc_text(char))
        i += 1

    return "".join(out)


# ---------------------------------------------------------------------------
# Line wrapping
# ---------------------------------------------------------------------------


def split_breakable_spaces(text: str) -> List[str]:
    """Split *text* at spaces that are not inside an HTML tag."""

    chunks: List[str] = []
    buffer: List[str] = []
    in_tag = False

    for char in text:
        if char == "<" and not in_tag:
            in_tag = True
        elif char == ">" and in_tag:
            in_tag = False

        if char == " " and not in_tag:
            chunks.append("".join(buffer))
            buffer = []
        else:
            buffer.append(char)

    chunks.append("".join(buffer))
    return [chunk for chunk in chunks if chunk]


def visible_length(text: str) -> int:
    return len(TAG_RE.sub("", text))


def wrap_text(text: str, width: int = 80) -> List[str]:
    """Wrap rendered inline HTML.

    The width is measured in visible, non-whitespace characters.  A new line
    is started at the last space before the limit is exceeded, exactly as
    required by rule 8.
    """

    chunks = split_breakable_spaces(text)
    if not chunks:
        return [""]

    lines: List[str] = []
    current: List[str] = []
    current_length = 0

    for chunk in chunks:
        chunk_length = visible_length(chunk)
        if current and current_length + chunk_length > width:
            lines.append(" ".join(current))
            current = [chunk]
            current_length = chunk_length
        else:
            current.append(chunk)
            current_length += chunk_length

    if current:
        lines.append(" ".join(current))
    return lines


def add_text(lines: List[str], depth: int, rendered: str) -> None:
    # A rendered inline fragment normally has no newlines, but non-inline
    # objects such as <img> split the surrounding text into separate lines.
    parts = rendered.split("\n")
    multiple_parts = len(parts) > 1
    for part in parts:
        if multiple_parts and part == "":
            continue
        for wrapped in wrap_text(part):
            lines.append(indent(depth) + wrapped)


# ---------------------------------------------------------------------------
# Block parsing
# ---------------------------------------------------------------------------

HEADING_RE = re.compile(r"^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
ITEM_RE = re.compile(r"^(\s*)([*+-]|\d+[.)])\s+(.*)$")
HR_RE = re.compile(r"^ {0,3}([-*_])(?:\s*\1){2,}\s*$")
FENCE_RE = re.compile(r"^ {0,3}(```+|~~~+)")
FOOTNOTE_DEF_RE = re.compile(r"^\[\^([^\]]+)\]:\s?(.*)$")
TABLE_SEP_CELL_RE = re.compile(r"^:?-+:?$")
CHECKBOX_RE = re.compile(r"^\[([ xX])\]\s?(.*)$")


def leading_whitespace(line: str) -> int:
    prefix = line[: len(line) - len(line.lstrip(" \t"))]
    return len(prefix.expandtabs(4))


def split_table_row(line: str) -> List[str]:
    """Split a Markdown table row on unescaped pipes."""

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
    return all(TABLE_SEP_CELL_RE.match(cell.replace(" ", "")) for cell in cells)


def is_fence_close(line: str, fence_char: str) -> bool:
    stripped = line.strip()
    return (
        len(stripped) >= 3
        and all(char == fence_char for char in stripped)
    )


def starts_block(lines: List[str], index: int) -> bool:
    line = lines[index]
    if not line.strip():
        return True
    if FENCE_RE.match(line):
        return True
    if HEADING_RE.match(line):
        return True
    if HR_RE.match(line):
        return True
    if line.lstrip().startswith(">"):
        return True
    if ITEM_RE.match(line):
        return True
    if is_table_start(lines, index):
        return True
    return False


# --- Lists -----------------------------------------------------------------


def parse_list(
    lines: List[str],
    start: int,
    base_indent: int,
    ordered: Optional[bool] = None,
) -> Tuple[List[dict], int, bool]:
    """Parse a list starting at *start* whose markers are at *base_indent*."""

    items: List[dict] = []
    i = start
    n = len(lines)

    while i < n:
        line = lines[i]

        if not line.strip():
            look = i + 1
            while look < n and not lines[look].strip():
                look += 1
            if look < n:
                match = ITEM_RE.match(lines[look])
                if match and len(match.group(1).expandtabs(4)) >= base_indent:
                    i = look
                    continue
            break

        match = ITEM_RE.match(line)
        if not match:
            break

        line_indent = len(match.group(1).expandtabs(4))
        if line_indent != base_indent:
            break

        marker = match.group(2)
        marker_ordered = marker not in ("*", "+", "-")
        if ordered is None:
            ordered = marker_ordered
        elif marker_ordered != ordered:
            break

        content = match.group(3)
        i += 1

        checkbox: Optional[str] = None
        checkbox_match = CHECKBOX_RE.match(content)
        if checkbox_match:
            checkbox = (
                "checked"
                if checkbox_match.group(1).lower() == "x"
                else "unchecked"
            )
            content = checkbox_match.group(2)

        text_parts = [content] if content else []

        # Collect continuation lines belonging to this item, but stop when a
        # nested or sibling list begins.
        while i < n:
            continuation = lines[i]

            if not continuation.strip():
                look = i + 1
                while look < n and not lines[look].strip():
                    look += 1
                if look < n:
                    next_match = ITEM_RE.match(lines[look])
                    if next_match:
                        next_indent = len(
                            next_match.group(1).expandtabs(4)
                        )
                        if next_indent >= base_indent:
                            i = look
                            break
                    if leading_whitespace(lines[look]) > line_indent:
                        text_parts.append(lines[look].strip())
                        i = look + 1
                        continue
                break

            next_match = ITEM_RE.match(continuation)
            if next_match:
                next_indent = len(next_match.group(1).expandtabs(4))
                if next_indent > line_indent:
                    break
                break

            if leading_whitespace(continuation) > line_indent:
                text_parts.append(continuation.strip())
                i += 1
            else:
                break

        children: List[Tuple[bool, List[dict]]] = []

        if i < n:
            next_match = ITEM_RE.match(lines[i])
            if next_match:
                next_indent = len(next_match.group(1).expandtabs(4))
                if next_indent > line_indent:
                    child_ordered = next_match.group(2) not in (
                        "*",
                        "+",
                        "-",
                    )
                    child_items, i, child_ordered = parse_list(
                        lines, i, next_indent, child_ordered
                    )
                    children.append((child_ordered, child_items))

        items.append(
            {
                "text": " ".join(part for part in text_parts if part.strip()),
                "checkbox": checkbox,
                "children": children,
            }
        )

    return items, i, bool(ordered)


def render_list(
    items: List[dict],
    depth: int,
    ordered: bool,
    ctx: Context,
) -> List[str]:
    tag = "ol" if ordered else "ul"
    lines = [indent(depth) + "<{}>".format(tag)]

    for item in items:
        lines.append(indent(depth + 1) + "<li>")
        content_depth = depth + 2

        if item["checkbox"] is not None:
            attributes = (
                " disabled checked"
                if item["checkbox"] == "checked"
                else " disabled"
            )
            lines.append(
                indent(content_depth)
                + '<input type="checkbox"{}>'.format(attributes)
            )

        if item["text"]:
            add_text(
                lines,
                content_depth,
                render_inline(item["text"], ctx),
            )

        for child_ordered, child_items in item["children"]:
            lines.extend(
                render_list(
                    child_items, content_depth, child_ordered, ctx
                )
            )

        lines.append(indent(depth + 1) + "</li>")

    lines.append(indent(depth) + "</{}>".format(tag))
    return lines


# --- Blocks ----------------------------------------------------------------


def render_blocks(lines: List[str], depth: int, ctx: Context) -> List[str]:
    out: List[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]

        if not line.strip():
            i += 1
            continue

        # Fenced code block.
        fence_match = FENCE_RE.match(line)
        if fence_match:
            fence_char = fence_match.group(1)[0]
            i += 1
            code_lines: List[str] = []
            while i < n and not is_fence_close(lines[i], fence_char):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1

            out.append(indent(depth) + "<pre>")
            for code_line in code_lines:
                out.append(indent(depth + 1) + esc_text(code_line))
            out.append(indent(depth) + "</pre>")
            continue

        # Heading.
        heading_match = HEADING_RE.match(line)
        if heading_match:
            level = len(heading_match.group(1))
            text = heading_match.group(2)
            out.append(indent(depth) + "<h{}>".format(level))
            add_text(out, depth + 1, render_inline(text, ctx))
            out.append(indent(depth) + "</h{}>".format(level))
            i += 1
            continue

        # Horizontal rule.
        if HR_RE.match(line):
            out.append(indent(depth) + "<hr>")
            i += 1
            continue

        # Blockquote.
        if line.lstrip().startswith(">"):
            inner: List[str] = []
            while i < n:
                if not lines[i].strip():
                    look = i + 1
                    while look < n and not lines[look].strip():
                        look += 1
                    if look < n and lines[look].lstrip().startswith(">"):
                        inner.append("")
                        i += 1
                        continue
                    break

                if not lines[i].lstrip().startswith(">"):
                    break

                stripped = lines[i].lstrip()[1:]
                if stripped.startswith(" "):
                    stripped = stripped[1:]
                inner.append(stripped)
                i += 1

            out.append(indent(depth) + "<blockquote>")
            out.extend(render_blocks(inner, depth + 1, ctx))
            out.append(indent(depth) + "</blockquote>")
            continue

        # Table.
        if is_table_start(lines, i):
            header_cells = split_table_row(lines[i])
            i += 2
            body_rows: List[List[str]] = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                body_rows.append(split_table_row(lines[i]))
                i += 1

            out.append(indent(depth) + "<table>")

            out.append(indent(depth + 1) + "<tr>")
            for cell in header_cells:
                out.append(indent(depth + 2) + '<th align="center">')
                add_text(out, depth + 3, render_inline(cell, ctx))
                out.append(indent(depth + 2) + "</th>")
            out.append(indent(depth + 1) + "</tr>")

            for row in body_rows:
                out.append(indent(depth + 1) + "<tr>")
                for column in range(len(header_cells)):
                    cell = row[column] if column < len(row) else ""
                    out.append(
                        indent(depth + 2) + '<td align="center">'
                    )
                    add_text(out, depth + 3, render_inline(cell, ctx))
                    out.append(indent(depth + 2) + "</td>")
                out.append(indent(depth + 1) + "</tr>")

            out.append(indent(depth) + "</table>")
            continue

        # List.
        item_match = ITEM_RE.match(line)
        if item_match:
            base_indent = len(item_match.group(1).expandtabs(4))
            items, next_index, ordered = parse_list(
                lines, i, base_indent
            )
            out.extend(render_list(items, depth, ordered, ctx))
            i = next_index
            continue

        # Paragraph: consume lines until a blank line or a new block.
        paragraph: List[str] = []
        while i < n and lines[i].strip():
            if paragraph and starts_block(lines, i):
                break
            paragraph.append(lines[i].strip())
            i += 1

        out.append(indent(depth) + "<p>")
        add_text(out, depth + 1, render_inline(" ".join(paragraph), ctx))
        out.append(indent(depth) + "</p>")

    return out


# ---------------------------------------------------------------------------
# Footnotes and document conversion
# ---------------------------------------------------------------------------


def extract_footnotes(
    lines: List[str],
) -> Tuple[List[str], Dict[str, str]]:
    """Remove footnote definitions from the document body."""

    definitions: Dict[str, str] = {}
    body: List[str] = []
    i = 0
    n = len(lines)
    fence_char: Optional[str] = None

    while i < n:
        line = lines[i]

        # Footnote-like lines inside fenced code blocks are code, not
        # definitions.
        if fence_char is not None:
            body.append(line)
            if is_fence_close(line, fence_char):
                fence_char = None
            i += 1
            continue

        fence_match = FENCE_RE.match(line)
        if fence_match:
            fence_char = fence_match.group(1)[0]
            body.append(line)
            i += 1
            continue

        match = FOOTNOTE_DEF_RE.match(lines[i])
        if not match:
            body.append(lines[i])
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
                if look < n and (
                    lines[look].startswith(" ")
                    or lines[look].startswith("\t")
                ):
                    i = look
                    continue
                break

            if continuation.startswith(" ") or continuation.startswith(
                "\t"
            ):
                parts.append(continuation.strip())
                i += 1
            else:
                break

        definitions[name] = " ".join(parts)

    return body, definitions


def render_footnotes(ctx: Context) -> List[str]:
    lines: List[str] = []
    index = 0

    while index < len(ctx.footnote_order):
        name = ctx.footnote_order[index]
        number = ctx.footnote_numbers[name]
        content = ctx.footnote_defs.get(name, "")

        lines.append(indent(0) + '<p id="{}">'.format(esc_attr(name)))
        add_text(
            lines,
            1,
            render_inline("[{}] {}".format(number, content), ctx),
        )
        lines.append(indent(0) + "</p>")

        index += 1

    return lines


def convert(markdown: str) -> str:
    normalized = markdown.replace("\r\n", "\n").replace("\r", "\n")
    source_lines = normalized.split("\n")
    body, footnote_definitions = extract_footnotes(source_lines)

    ctx = Context(footnote_definitions)
    output = render_blocks(body, 0, ctx)
    output.extend(render_footnotes(ctx))

    return "\n".join(output)


def main() -> int:
    result = convert(sys.stdin.read())
    if result:
        sys.stdout.write(result + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
