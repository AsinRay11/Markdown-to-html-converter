#!/usr/bin/env python3
"""A small, dependency-free Markdown to HTML converter.

The program reads Markdown from standard input and writes an HTML fragment
to standard output.  It intentionally implements the Markdown parsing itself
instead of using a third-party Markdown library.

Supported syntax
----------------
* ATX headings (``#`` ... ``######``) and setext headings
* paragraphs and hard line breaks
* emphasis (``*text*`` / ``_text_``) and strong emphasis (``**text**``)
* strikethrough (``~~text~~``)
* inline code and fenced code blocks
* links, images and autolinks
* ordered and unordered lists, including nested lists
* block quotes (including nested block quotes)
* horizontal rules
* escaping of HTML special characters

Output formatting
-----------------
Every element starts on a new line.  An element is printed on a single line
when its complete (compact) HTML representation is shorter than 32
characters; otherwise its content is written on separate, indented lines.
Nested elements are indented with one tab per nesting level.
"""

from __future__ import annotations

import re
import sys
from typing import Dict, List, Optional, Tuple

COMPACT_LIMIT = 32

ATX_HEADING_RE = re.compile(r"^(#{1,6})(?:[ \t]+(.*?))?[ \t]*#*[ \t]*$")
SETEXT_UNDERLINE_RE = re.compile(r"^(=+|-+)[ \t]*$")
HR_RE = re.compile(r"^[ \t]*((\*[ \t]*){3,}|(-[ \t]*){3,}|(_[ \t]*){3,})$")
FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
LIST_RE = re.compile(r"^([ \t]*)([-+*]|\d{1,9}[.)])([ \t]+)(.*)$")
AUTOLINK_RE = re.compile(r"<((?:https?|ftp)://[^ >]+|mailto:[^ >]+|[^ <>@]+@[^ <>@]+\.[^ <>@]+)>")


# ---------------------------------------------------------------------------
# HTML tree
# ---------------------------------------------------------------------------


class Node:
    """A very small HTML element tree node."""

    def __init__(
        self,
        tag: str,
        inline: str = "",
        blocks: Optional[List["Node"]] = None,
        attrs: Optional[Dict[str, str]] = None,
        void: bool = False,
        raw: Optional[str] = None,
    ) -> None:
        self.tag = tag
        self.inline = inline
        self.blocks = blocks if blocks is not None else []
        self.attrs = attrs or {}
        self.void = void
        self.raw = raw

    def attr_string(self) -> str:
        return "".join(
            ' {}="{}"'.format(name, escape_attr(value))
            for name, value in self.attrs.items()
        )


def escape_text(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def escape_attr(text: str) -> str:
    return escape_text(text).replace('"', "&quot;")


def compact(node: Node) -> str:
    """Return a node as compact HTML (no formatting whitespace)."""
    if node.raw is not None:
        return node.raw
    open_tag = "<{}{}>".format(node.tag, node.attr_string())
    if node.void:
        return open_tag
    content = node.inline + "".join(compact(child) for child in node.blocks)
    return "{}{}</{}>".format(open_tag, content, node.tag)


def render(node: Node, depth: int = 0) -> str:
    """Render a node as indented HTML following the output specification."""
    indent = "\t" * depth
    if node.raw is not None:
        return indent + node.raw

    compact_html = compact(node)
    if len(compact_html) < COMPACT_LIMIT:
        return indent + compact_html

    if node.void:
        return indent + compact_html

    open_tag = "<{}{}>".format(node.tag, node.attr_string())
    lines = [indent + open_tag]

    if node.inline:
        for line in node.inline.split("\n"):
            lines.append("\t" * (depth + 1) + line)

    for child in node.blocks:
        lines.append(render(child, depth + 1))

    lines.append(indent + "</{}>".format(node.tag))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Inline parsing
# ---------------------------------------------------------------------------


def escape_markdown_escapes(text: str) -> str:
    """Remove backslash escapes from a plain text fragment."""
    out: List[str] = []
    i = 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text):
            out.append(text[i + 1])
            i += 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def find_unescaped(text: str, delim: str, start: int) -> int:
    """Find *delim* at or after *start*, honouring backslash escapes."""
    i = start
    end = len(text) - len(delim)
    while i <= end:
        if text[i] == "\\" and i + 1 < len(text):
            i += 2
            continue
        if text.startswith(delim, i):
            if len(delim) == 1:
                # Do not let a single '*'/'_' delimiter match part of a
                # double delimiter such as '**'.
                if (i + 1 < len(text) and text[i + 1] == delim) or (
                    i > 0 and text[i - 1] == delim
                ):
                    i += 1
                    continue
            return i
        i += 1
    return -1


def parse_link(text: str, start: int, image: bool) -> Optional[Tuple[str, int]]:
    """Parse a Markdown link or image beginning at *start*."""
    label_start = start + 2 if image else start + 1
    depth = 1
    i = label_start
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            i += 2
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                break
        i += 1

    if i >= len(text) or depth != 0:
        return None
    if i + 1 >= len(text) or text[i + 1] != "(":
        return None

    label = text[label_start:i]
    dest_start = i + 2
    paren_depth = 1
    j = dest_start
    while j < len(text):
        ch = text[j]
        if ch == "\\" and j + 1 < len(text):
            j += 2
            continue
        if ch == "(":
            paren_depth += 1
        elif ch == ")":
            paren_depth -= 1
            if paren_depth == 0:
                break
        j += 1

    if j >= len(text) or paren_depth != 0:
        return None

    destination = text[dest_start:j].strip()
    url = destination
    title: Optional[str] = None
    if destination:
        parts = destination.split(None, 1)
        url = parts[0].strip("<>")
        if len(parts) > 1:
            title_part = parts[1].strip()
            if (
                len(title_part) >= 2
                and title_part[0] in "\"'"
                and title_part[-1] == title_part[0]
            ):
                title = title_part[1:-1]

    if image:
        attrs = ' src="{}" alt="{}"'.format(
            escape_attr(escape_markdown_escapes(url)),
            escape_attr(escape_markdown_escapes(label)),
        )
        if title is not None:
            attrs += ' title="{}"'.format(escape_attr(escape_markdown_escapes(title)))
        return "<img{}>".format(attrs), j + 1

    attrs = ' href="{}"'.format(escape_attr(escape_markdown_escapes(url)))
    if title is not None:
        attrs += ' title="{}"'.format(escape_attr(escape_markdown_escapes(title)))
    return "<a{}>{}</a>".format(attrs, render_inline(label)), j + 1


def render_inline(text: str) -> str:
    """Convert inline Markdown to HTML."""
    out: List[str] = []
    i = 0
    length = len(text)

    while i < length:
        ch = text[i]

        # Backslash escape.
        if ch == "\\" and i + 1 < length:
            out.append(escape_text(text[i + 1]))
            i += 2
            continue

        # Inline code.
        if ch == "`":
            run_end = i
            while run_end < length and text[run_end] == "`":
                run_end += 1
            ticks = text[i:run_end]
            close = text.find(ticks, run_end)
            if close != -1:
                code = text[run_end:close]
                if (
                    len(code) >= 2
                    and code[0] == " "
                    and code[-1] == " "
                    and code.strip()
                ):
                    code = code[1:-1]
                out.append("<code>{}</code>".format(escape_text(code)))
                i = close + len(ticks)
                continue

        # Images (must be tested before links).
        if text.startswith("![", i):
            parsed = parse_link(text, i, image=True)
            if parsed is not None:
                html, i = parsed
                out.append(html)
                continue

        # Links.
        if ch == "[":
            parsed = parse_link(text, i, image=False)
            if parsed is not None:
                html, i = parsed
                out.append(html)
                continue

        # Strong emphasis.
        if text.startswith("**", i) or text.startswith("__", i):
            delim = text[i : i + 2]
            close = find_unescaped(text, delim, i + 2)
            if close != -1 and close > i + 2:
                out.append("<strong>{}</strong>".format(render_inline(text[i + 2 : close])))
                i = close + 2
                continue

        # Strikethrough.
        if text.startswith("~~", i):
            close = find_unescaped(text, "~~", i + 2)
            if close != -1 and close > i + 2:
                out.append("<del>{}</del>".format(render_inline(text[i + 2 : close])))
                i = close + 2
                continue

        # Emphasis.
        if ch in "*_":
            # Avoid treating intra-word underscores as emphasis.
            if ch == "_" and i > 0 and text[i - 1].isalnum():
                out.append(escape_text(ch))
                i += 1
                continue
            close = find_unescaped(text, ch, i + 1)
            if close != -1 and close > i + 1:
                out.append("<em>{}</em>".format(render_inline(text[i + 1 : close])))
                i = close + 1
                continue

        # Autolinks.
        if ch == "<":
            match = AUTOLINK_RE.match(text, i)
            if match:
                target = match.group(1)
                href = target if ":" in target.split("@")[0] else "mailto:" + target
                out.append(
                    '<a href="{}">{}</a>'.format(
                        escape_attr(href), escape_text(target)
                    )
                )
                i = match.end()
                continue

        # Ordinary text: consume until the next special character.
        j = i + 1
        while j < length and text[j] not in "\\`![]*_~<":
            j += 1
        out.append(escape_text(text[i:j]))
        i = j

    return "".join(out)


# ---------------------------------------------------------------------------
# Block parsing
# ---------------------------------------------------------------------------


def is_blank(line: str) -> bool:
    return line.strip() == ""


def get_indent_cols(line: str) -> int:
    col = 0
    for char in line:
        if char == " ":
            col += 1
        elif char == "\t":
            col += 4 - (col % 4)
        else:
            break
    return col


def strip_indent(line: str, cols: int) -> str:
    """Remove up to *cols* columns of leading whitespace from *line*."""
    col = 0
    index = 0
    while index < len(line) and col < cols:
        char = line[index]
        if char == " ":
            col += 1
            index += 1
        elif char == "\t":
            width = 4 - (col % 4)
            col += width
            index += 1
        else:
            break
    return line[index:]


def list_match(line: str) -> Optional[Tuple[int, str, str, str]]:
    match = LIST_RE.match(line)
    if match is None:
        return None
    indent = get_indent_cols(match.group(1))
    marker = match.group(2)
    spaces = match.group(3)
    content = match.group(4)
    return indent, marker, spaces, content


def is_ordered_marker(marker: str) -> bool:
    return marker[0].isdigit()


def is_block_start(line: str) -> bool:
    if FENCE_RE.match(line):
        return True
    if ATX_HEADING_RE.match(line):
        return True
    if HR_RE.match(line):
        return True
    if list_match(line) is not None:
        return True
    if line.lstrip().startswith(">"):
        return True
    return False


def join_paragraph_lines(raw_lines: List[str]) -> str:
    """Join paragraph lines, converting hard breaks to ``<br>``."""
    parts: List[str] = []
    for raw in raw_lines:
        hard_break = raw.endswith("  ")
        stripped = raw.strip()
        if stripped.endswith("\\") and not stripped.endswith("\\\\"):
            hard_break = True
            stripped = stripped[:-1].rstrip()

        if parts and parts[-1] != "\x00":
            parts.append(" ")
        if stripped:
            parts.append(stripped)
        if hard_break:
            parts.append("\x00")

    html = render_inline("".join(parts))
    return html.replace("\x00", "<br>")


def parse_fence(lines: List[str], start: int) -> Tuple[Node, int]:
    match = FENCE_RE.match(lines[start])
    assert match is not None
    marker = match.group(1)
    info = match.group(2).strip()
    fence_char = marker[0]
    fence_len = len(marker)

    content: List[str] = []
    i = start + 1
    while i < len(lines):
        stripped = lines[i].lstrip()
        if (
            stripped.startswith(fence_char * fence_len)
            and set(stripped.rstrip()) <= {fence_char}
        ):
            i += 1
            break
        content.append(lines[i])
        i += 1

    language = info.split()[0] if info else ""
    if language.startswith("{") and language.endswith("}"):
        language = language[1:-1].split(".")[-1].split()[0]
    class_attr = (
        ' class="language-{}"'.format(escape_attr(language)) if language else ""
    )
    raw = "<pre><code{}>{}</code></pre>".format(
        class_attr, escape_text("\n".join(content))
    )
    return Node("pre", raw=raw), i


def parse_list(lines: List[str], start: int) -> Tuple[Node, int]:
    first = list_match(lines[start])
    assert first is not None
    indent, first_marker, _, _ = first
    ordered = is_ordered_marker(first_marker)
    start_number = 1
    if ordered:
        try:
            start_number = int(re.match(r"\d+", first_marker).group(0))
        except (AttributeError, ValueError):
            start_number = 1

    items: List[Node] = []
    i = start
    length = len(lines)

    while i < length:
        match = list_match(lines[i])
        if match is None:
            break
        item_indent, marker, spaces, content = match
        if item_indent != indent:
            break
        if is_ordered_marker(marker) != ordered:
            break

        content_indent = item_indent + len(marker) + len(spaces)
        item_lines = [content]
        i += 1

        while i < length:
            line = lines[i]

            if is_blank(line):
                # Keep blank lines that separate blocks inside this item, but
                # stop when the next non-blank line belongs to the outer list.
                j = i
                while j < length and is_blank(lines[j]):
                    j += 1
                if j >= length:
                    i = j
                    break
                next_match = list_match(lines[j])
                if next_match is not None and next_match[0] <= indent:
                    break
                if next_match is None and get_indent_cols(lines[j]) < content_indent:
                    break
                item_lines.append("")
                i += 1
                continue

            next_match = list_match(line)
            if next_match is not None:
                next_indent = next_match[0]
                if next_indent <= indent:
                    break
                item_lines.append(strip_indent(line, content_indent))
                i += 1
                continue

            leading = get_indent_cols(line)
            if leading >= content_indent:
                item_lines.append(strip_indent(line, content_indent))
                i += 1
            elif leading > indent:
                item_lines.append(strip_indent(line, leading))
                i += 1
            else:
                if is_block_start(line):
                    break
                item_lines.append(line.strip())
                i += 1

        item_blocks = parse_blocks(item_lines)
        inline = ""
        child_blocks: List[Node] = []
        for block in item_blocks:
            if block.tag == "p" and not inline and not child_blocks:
                inline = block.inline
            else:
                child_blocks.append(block)
        items.append(Node("li", inline=inline, blocks=child_blocks))

    tag = "ol" if ordered else "ul"
    attrs: Dict[str, str] = {}
    if ordered and start_number != 1:
        attrs["start"] = str(start_number)
    return Node(tag, blocks=items, attrs=attrs), i


def parse_blockquote(lines: List[str], start: int) -> Tuple[Node, int]:
    quote_lines: List[str] = []
    i = start
    while i < len(lines):
        line = lines[i]
        stripped = line.lstrip()
        if stripped.startswith(">"):
            content = stripped[1:]
            if content.startswith(" "):
                content = content[1:]
            quote_lines.append(content)
            i += 1
        elif is_blank(line):
            if quote_lines:
                quote_lines.append("")
            i += 1
        elif quote_lines and not is_block_start(line):
            # Lazy continuation line.
            quote_lines.append(line.strip())
            i += 1
        else:
            break

    return Node("blockquote", blocks=parse_blocks(quote_lines)), i


def parse_blocks(lines: List[str]) -> List[Node]:
    blocks: List[Node] = []
    i = 0
    length = len(lines)

    while i < length:
        line = lines[i]

        if is_blank(line):
            i += 1
            continue

        # Fenced code block.
        if FENCE_RE.match(line):
            node, i = parse_fence(lines, i)
            blocks.append(node)
            continue

        # ATX heading.
        match = ATX_HEADING_RE.match(line)
        if match is not None:
            level = len(match.group(1))
            content = (match.group(2) or "").strip()
            blocks.append(Node("h{}".format(level), inline=render_inline(content)))
            i += 1
            continue

        # Horizontal rule (must be tested before a list marker).
        if HR_RE.match(line):
            blocks.append(Node("hr", void=True))
            i += 1
            continue

        # Setext heading.
        if i + 1 < length:
            underline = SETEXT_UNDERLINE_RE.match(lines[i + 1].strip())
            if underline is not None:
                level = 1 if underline.group(1)[0] == "=" else 2
                content = render_inline(line.strip())
                blocks.append(Node("h{}".format(level), inline=content))
                i += 2
                continue

        # Block quote.
        if line.lstrip().startswith(">"):
            node, i = parse_blockquote(lines, i)
            blocks.append(node)
            continue

        # List.
        if list_match(line) is not None:
            node, i = parse_list(lines, i)
            blocks.append(node)
            continue

        # Paragraph.  Keep trailing spaces so that hard line breaks can be
        # detected; join_paragraph_lines() strips them afterwards.
        paragraph_lines = [line.rstrip("\r")]
        i += 1
        while i < length and not is_blank(lines[i]):
            if is_block_start(lines[i]):
                break
            paragraph_lines.append(lines[i].rstrip("\r"))
            i += 1
        blocks.append(Node("p", inline=join_paragraph_lines(paragraph_lines)))

    return blocks


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def convert(markdown: str) -> str:
    """Convert a Markdown string to a formatted HTML fragment."""
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks = parse_blocks(lines)
    return "\n".join(render(block) for block in blocks)


def main() -> int:
    markdown = sys.stdin.read()
    html = convert(markdown)
    if html:
        sys.stdout.write(html + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
