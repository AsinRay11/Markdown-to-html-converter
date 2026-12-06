#!/usr/bin/env python3
"""A dependency-free Markdown to HTML converter.

The program reads Markdown from standard input and writes an HTML fragment to
standard output.  No third party Markdown/HTML library is used.

Output formatting rules (from AGENT.md)
----------------------------------------
* Every HTML element starts on a new line.
* Nested elements are indented with one tab per nesting level.
* An element's text also starts on a new line and is indented one level deeper
  than the element itself.
* The inline elements ``b``, ``strong``, ``i``, ``em``, ``mark``, ``small``,
  ``del``, ``ins``, ``sub``, ``sup``, ``code`` and ``a`` stay on the same line
  as the surrounding text.
* Rows longer than 80 characters (whitespace, indentation and tags are not
  counted) are wrapped with a plain newline at the last space before the
  limit.  A ``<br>`` is never inserted for this wrapping.
* Every ``th`` and ``td`` element has an ``align="center"`` attribute.
* Footnotes are rendered as ``<sup><a href="#name">n</a></sup>`` references
  and ``<p id="name">[n] content</p>`` definitions.
"""

from __future__ import annotations

import re
import sys
from typing import Dict, Iterable, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

INLINE_TAGS = {
    "b", "strong", "i", "em", "mark", "small", "del", "ins", "sub", "sup",
    "code", "a",
}

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}

# Raw HTML is only passed through for harmless phrasing tags.  Everything else
# (for example <script>) is escaped as ordinary text.
RAW_HTML_TAGS = INLINE_TAGS | {
    "abbr", "br", "cite", "img", "kbd", "q", "s", "span", "time", "u", "var",
}

LINE_LIMIT = 80
BR_SENTINEL = "\x00"

# ---------------------------------------------------------------------------
# Node model
# ---------------------------------------------------------------------------


class Text:
    __slots__ = ("value",)

    def __init__(self, value: str) -> None:
        self.value = value


class Element:
    __slots__ = (
        "tag", "children", "attrs", "void", "inline", "raw_open", "raw_close",
    )

    def __init__(
        self,
        tag: str,
        children: Optional[List[object]] = None,
        attrs: Optional[List[Tuple[str, Optional[str]]]] = None,
        void: bool = False,
        inline: bool = False,
        raw_open: Optional[str] = None,
        raw_close: Optional[str] = None,
    ) -> None:
        self.tag = tag
        self.children = children if children is not None else []
        self.attrs = attrs if attrs is not None else []
        self.void = void
        self.inline = inline
        self.raw_open = raw_open
        self.raw_close = raw_close


class CodeBlock:
    __slots__ = ("lines", "language")

    def __init__(self, lines: List[str], language: str = "") -> None:
        self.lines = lines
        self.language = language


class ListItem:
    __slots__ = ("lines", "task", "blocks")

    def __init__(
        self,
        lines: List[str],
        task: Optional[str] = None,
        blocks: Optional[List[object]] = None,
    ) -> None:
        self.lines = lines
        self.task = task
        self.blocks = blocks


# ---------------------------------------------------------------------------
# Footnotes
# ---------------------------------------------------------------------------


class Footnotes:
    """Collects footnote definitions and assigns reference numbers."""

    def __init__(self, definitions: Optional[Dict[str, str]] = None) -> None:
        self.definitions = definitions if definitions is not None else {}
        self.numbers: Dict[str, int] = {}
        self.order: List[str] = []

    def reference(self, name: str) -> int:
        if name not in self.numbers:
            self.numbers[name] = len(self.numbers) + 1
            self.order.append(name)
        return self.numbers[name]

    def number(self, name: str) -> int:
        return self.reference(name)


# ---------------------------------------------------------------------------
# Escaping and tag rendering
# ---------------------------------------------------------------------------


def escape_text(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def escape_attr(value: str) -> str:
    return escape_text(value).replace('"', "&quot;")


def open_tag(node: Element) -> str:
    if node.raw_open is not None:
        return node.raw_open
    parts = [node.tag]
    for name, value in node.attrs:
        if value is None:
            parts.append(name)
        else:
            parts.append('%s="%s"' % (name, escape_attr(value)))
    return "<" + " ".join(parts) + ">"


def close_tag(node: Element) -> str:
    if node.raw_close is not None:
        return node.raw_close
    return "</" + node.tag + ">"


def serialize_inline(node: object) -> str:
    """Serialize a node without introducing line breaks."""
    if isinstance(node, Text):
        return escape_text(node.value)
    if isinstance(node, CodeBlock):
        return "<code>" + escape_text(" ".join(node.lines)) + "</code>"
    if isinstance(node, Element):
        if node.void:
            return open_tag(node)
        inner = "".join(serialize_inline(child) for child in node.children)
        return open_tag(node) + inner + close_tag(node)
    if isinstance(node, ListItem):
        return ""
    return ""


# ---------------------------------------------------------------------------
# Line wrapping
# ---------------------------------------------------------------------------


def _visible_length(markup: str) -> int:
    """Count characters that are neither whitespace nor part of an HTML tag."""
    count = 0
    in_tag = False
    for char in markup:
        if char == "<":
            in_tag = True
        elif char == ">":
            in_tag = False
        elif not in_tag and not char.isspace():
            count += 1
    return count


def _text_tokens(value: str) -> Iterable[Tuple[str, str]]:
    """Yield ``("word", markup)`` and ``("space", "")`` tokens for text."""
    escaped = escape_text(value)
    for part in re.split(r"(\s+)", escaped):
        if not part:
            continue
        if part.isspace():
            yield ("space", "")
        else:
            yield ("word", part)


def _wrap_tokens(
    tokens: List[Tuple[str, str]], indent: str, limit: int = LINE_LIMIT
) -> List[str]:
    """Greedily wrap tokens at spaces, ignoring whitespace/tags in the count."""
    lines: List[str] = []
    current = ""
    current_visible = 0
    has_word = False
    pending_space = False

    for kind, value in tokens:
        if kind == "space":
            if has_word:
                pending_space = True
            continue

        value_visible = _visible_length(value)
        if has_word and pending_space and current_visible + value_visible > limit:
            lines.append(indent + current)
            current = value
            current_visible = value_visible
        else:
            if has_word and pending_space:
                current += " "
            current += value
            current_visible += value_visible

        has_word = True
        pending_space = False

    if has_word:
        lines.append(indent + current)
    return lines


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def render_content(children: List[object], depth: int, out: List[str]) -> None:
    """Render mixed inline content, flushing text around block elements."""
    indent = "\t" * depth
    tokens: List[Tuple[str, str]] = []

    def flush() -> None:
        if tokens:
            out.extend(_wrap_tokens(tokens, indent))
            tokens.clear()

    for child in children:
        if isinstance(child, Text):
            tokens.extend(_text_tokens(child.value))
        elif isinstance(child, Element) and child.inline:
            tokens.append(("word", serialize_inline(child)))
        else:
            flush()
            render_block(child, depth, out)
    flush()


def render_code_block(node: CodeBlock, depth: int, out: List[str]) -> None:
    indent = "\t" * depth
    code_indent = "\t" * (depth + 1)
    text_indent = "\t" * (depth + 2)
    out.append(indent + "<pre>")
    attrs = ""
    if node.language:
        attrs = ' class="language-%s"' % escape_attr(node.language)
    out.append(code_indent + "<code" + attrs + ">")
    for line in node.lines:
        out.append(text_indent + escape_text(line))
    out.append(code_indent + "</code>")
    out.append(indent + "</pre>")


def render_list_item(item: ListItem, depth: int, out: List[str]) -> None:
    indent = "\t" * depth
    content_depth = depth + 1
    out.append(indent + "<li>")

    if item.task is not None:
        attrs = 'type="checkbox"'
        if item.task == "checked":
            attrs += " checked"
        attrs += " disabled"
        out.append("\t" * content_depth + "<input " + attrs + ">")

    blocks = item.blocks if item.blocks is not None else []
    is_loose = any(not line.strip() for line in item.lines)
    first_paragraph = True
    for block in blocks:
        if (
            first_paragraph
            and isinstance(block, Element)
            and block.tag == "p"
            and (not is_loose or len(blocks) == 1)
        ):
            render_content(block.children, content_depth, out)
        else:
            render_block(block, content_depth, out)
        first_paragraph = False

    out.append(indent + "</li>")


def render_block(node: object, depth: int, out: List[str]) -> None:
    indent = "\t" * depth

    if isinstance(node, CodeBlock):
        render_code_block(node, depth, out)
        return

    if isinstance(node, ListItem):
        render_list_item(node, depth, out)
        return

    if not isinstance(node, Element):
        return

    if node.inline:
        # An inline element at block level is still shown on a text row.
        render_content([node], depth + 1, out)
        return

    out.append(indent + open_tag(node))
    if node.void:
        return

    if node.tag in ("ul", "ol"):
        for item in node.children:
            if isinstance(item, ListItem):
                render_list_item(item, depth + 1, out)
    else:
        render_content(node.children, depth + 1, out)

    out.append(indent + close_tag(node))


# ---------------------------------------------------------------------------
# Inline parsing
# ---------------------------------------------------------------------------

_AUTOLINK_RE = re.compile(r"<((?:https?|ftp|mailto):[^ >]+)>", re.I)
_EMAIL_RE = re.compile(r"<([^ <>@]+@[^ <>@]+)>")
_RAW_TAG_RE = re.compile(r"<([A-Za-z][A-Za-z0-9-]*)([^<>]*?)(/?)>")


class _InlineParser:
    def __init__(self, source: str, footnotes: Optional[Footnotes]) -> None:
        self.s = source
        self.i = 0
        self.n = len(source)
        self.footnotes = footnotes

    def parse(self) -> List[object]:
        nodes: List[object] = []
        buffer: List[str] = []

        def flush() -> None:
            if buffer:
                nodes.append(Text("".join(buffer)))
                buffer.clear()

        while self.i < self.n:
            ch = self.s[self.i]

            if ch == "\\":
                if self.i + 1 < self.n:
                    buffer.append(self.s[self.i + 1])
                    self.i += 2
                else:
                    buffer.append("\\")
                    self.i += 1
                continue

            if ch == "`":
                node = self._code_span()
                if node is not None:
                    flush()
                    nodes.append(node)
                    continue

            if self.s.startswith("![", self.i):
                node = self._link_or_image(image=True)
                if node is not None:
                    flush()
                    nodes.append(node)
                    continue

            if self.s.startswith("[^", self.i):
                node = self._footnote_reference()
                if node is not None:
                    flush()
                    nodes.append(node)
                    continue

            if ch == "[":
                node = self._link_or_image(image=False)
                if node is not None:
                    flush()
                    nodes.append(node)
                    continue

            if ch == "<":
                node = self._angle()
                if node is not None:
                    flush()
                    nodes.append(node)
                    continue

            node = self._emphasis()
            if node is not None:
                flush()
                nodes.append(node)
                continue

            if ch == BR_SENTINEL:
                flush()
                nodes.append(Element("br", void=True, inline=False))
                self.i += 1
                continue

            buffer.append(ch)
            self.i += 1

        flush()
        return nodes

    # -- helpers ----------------------------------------------------------

    def _code_span(self) -> Optional[Element]:
        start = self.i
        match = re.match(r"`+", self.s[start:])
        if match is None:
            return None
        ticks = match.group(0)
        end = self.s.find(ticks, start + len(ticks))
        if end == -1:
            return None
        content = self.s[start + len(ticks):end]
        if (
            content.startswith(" ")
            and content.endswith(" ")
            and content.strip()
        ):
            content = content[1:-1]
        self.i = end + len(ticks)
        return Element("code", [Text(content)], inline=True)

    def _footnote_reference(self) -> Optional[Element]:
        end = self.s.find("]", self.i + 2)
        if end == -1:
            return None
        name = self.s[self.i + 2:end]
        if not name or "\n" in name:
            return None
        # ``[^x](url)`` is a normal link whose label starts with a caret.
        if end + 1 < self.n and self.s[end + 1] == "(":
            return None
        self.i = end + 1
        number = 1
        if self.footnotes is not None:
            number = self.footnotes.reference(name)
        link = Element(
            "a", [Text(str(number))], attrs=[("href", "#" + name)],
            inline=True,
        )
        return Element("sup", [link], inline=True)

    def _link_or_image(self, image: bool) -> Optional[Element]:
        start = self.i
        prefix = "![" if image else "["
        label_start = start + len(prefix)
        close = label_start
        label_depth = 1
        while close < self.n:
            if self.s[close] == "\\":
                close += 2
                continue
            if self.s[close] == "[":
                label_depth += 1
            elif self.s[close] == "]":
                label_depth -= 1
                if label_depth == 0:
                    break
            close += 1
        if close >= self.n or close + 1 >= self.n or self.s[close + 1] != "(":
            return None

        label = self.s[label_start:close]
        pos = close + 2
        depth = 1
        while pos < self.n:
            if self.s[pos] == "\\":
                pos += 2
                continue
            if self.s[pos] == "(":
                depth += 1
            elif self.s[pos] == ")":
                depth -= 1
                if depth == 0:
                    break
            pos += 1
        if pos >= self.n:
            return None

        target = self.s[close + 2:pos].strip()
        url, title = self._split_link_target(target)
        self.i = pos + 1
        children = parse_inline(label, self.footnotes)

        if image:
            attrs: List[Tuple[str, Optional[str]]] = [
                ("src", url), ("alt", plain_text(children)),
            ]
            if title:
                attrs.append(("title", title))
            return Element("img", attrs=attrs, void=True, inline=False)

        attrs = [("href", url)]
        if title:
            attrs.append(("title", title))
        return Element("a", children, attrs=attrs, inline=True)

    @staticmethod
    def _split_link_target(target: str) -> Tuple[str, str]:
        if not target:
            return "", ""
        if target.startswith("<"):
            end = target.find(">")
            if end != -1:
                return target[1:end], target[end + 1:].strip().strip("\"'")
        match = re.match(
            r"^(\S+?)(?:\s+[\"'(](.*?)[\"')])?\s*$", target, re.S
        )
        if match is None:
            return target, ""
        return match.group(1), (match.group(2) or "")

    def _angle(self) -> Optional[Element]:
        match = _AUTOLINK_RE.match(self.s, self.i)
        if match is not None:
            url = match.group(1)
            self.i = match.end()
            return Element(
                "a", [Text(url)], attrs=[("href", url)], inline=True
            )

        match = _EMAIL_RE.match(self.s, self.i)
        if match is not None:
            address = match.group(1)
            self.i = match.end()
            return Element(
                "a", [Text(address)],
                attrs=[("href", "mailto:" + address)], inline=True,
            )

        match = _RAW_TAG_RE.match(self.s, self.i)
        if match is None:
            return None
        tag = match.group(1).lower()
        raw_open = match.group(0)
        self_closing = match.group(3) == "/"

        if tag not in RAW_HTML_TAGS and tag not in VOID_TAGS:
            return None

        if tag in VOID_TAGS:
            self.i += len(raw_open)
            return Element(
                tag, void=True, inline=tag in INLINE_TAGS, raw_open=raw_open
            )

        if self_closing:
            self.i += len(raw_open)
            return Element(
                tag, void=True, inline=tag in INLINE_TAGS, raw_open=raw_open
            )

        close_re = re.compile(r"</" + re.escape(tag) + r"\s*>", re.I)
        closing = close_re.search(self.s, self.i + len(raw_open))
        if closing is None:
            return None

        inner = self.s[self.i + len(raw_open):closing.start()]
        self.i = closing.end()
        children = parse_inline(inner, self.footnotes)
        return Element(
            tag,
            children,
            inline=tag in INLINE_TAGS,
            raw_open=raw_open,
            raw_close=closing.group(0),
        )

    def _emphasis(self) -> Optional[Element]:
        for delim in ("***", "___"):
            if self.s.startswith(delim, self.i):
                node = self._make_delimited(delim, "strong", wrap_em=True)
                if node is not None:
                    return node

        pairs = (
            ("**", "strong"),
            ("__", "strong"),
            ("~~", "del"),
            ("==", "mark"),
            ("++", "ins"),
            ("^^", "ins"),
            ("--", "small"),
            ("*", "em"),
            ("_", "em"),
            ("~", "sub"),
            ("^", "sup"),
        )
        for delim, tag in pairs:
            if self.s.startswith(delim, self.i):
                node = self._make_delimited(delim, tag)
                if node is not None:
                    return node
        return None

    def _make_delimited(
        self, delim: str, tag: str, wrap_em: bool = False
    ) -> Optional[Element]:
        start = self.i
        after = start + len(delim)
        if after >= self.n or self.s[after].isspace():
            return None
        if delim in ("_", "__", "___"):
            if start > 0 and self.s[start - 1].isalnum():
                return None
        if len(delim) == 1 and self.s.startswith(delim * 2, start):
            return None

        close = self._find_closing(delim, after)
        if close == -1:
            return None
        content = self.s[after:close]
        if not content or content[0].isspace() or content[-1].isspace():
            return None

        self.i = close + len(delim)
        children = parse_inline(content, self.footnotes)
        if wrap_em:
            inner = Element("em", children, inline=True)
            return Element("strong", [inner], inline=True)
        return Element(tag, children, inline=True)

    def _find_closing(self, delim: str, start: int) -> int:
        j = start
        length = len(delim)
        run_char = delim[0] if all(c == delim[0] for c in delim) else None
        single_fallback = -1
        while j <= self.n - length:
            if self.s[j] == "\\":
                j += 2
                continue

            if run_char is not None and self.s[j] == run_char:
                end = j
                while end < self.n and self.s[end] == run_char:
                    end += 1
                run_length = end - j
                if run_length >= length:
                    if length == 1:
                        if run_length % 2 == 1:
                            return end - 1
                        if single_fallback == -1:
                            single_fallback = j
                    else:
                        # Prefer the outer part of an odd run and the inner
                        # part of an even run.
                        if run_length % 2 == 1:
                            return end - length
                        return j
                j = end
                continue

            if self.s.startswith(delim, j):
                return j
            j += 1
        return single_fallback


def parse_inline(
    source: str, footnotes: Optional[Footnotes] = None
) -> List[object]:
    return _InlineParser(source, footnotes).parse()


def plain_text(nodes: List[object]) -> str:
    """Return the textual content of inline nodes, dropping tags."""
    parts: List[str] = []
    for node in nodes:
        if isinstance(node, Text):
            parts.append(node.value)
        elif isinstance(node, Element):
            parts.append(plain_text(node.children))
        elif isinstance(node, CodeBlock):
            parts.append(" ".join(node.lines))
    return "".join(parts)


# ---------------------------------------------------------------------------
# Block parsing
# ---------------------------------------------------------------------------

_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
_SETEXT_RE = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
_HR_RE = re.compile(
    r"^ {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$"
)
_LIST_RE = re.compile(r"^( *)([-+*]|\d{1,9}[.)])( +|$)(.*)$")
_TASK_RE = re.compile(r"^\[([ xX])\](?:[ \t]+(.*))?$")


def is_table_separator(line: str) -> bool:
    if "|" not in line:
        return False
    cells = split_table_row(line)
    found = False
    for cell in cells:
        cell = cell.strip()
        if not cell:
            continue
        if not re.fullmatch(r":?-+:?", cell):
            return False
        found = True
    return found


def split_table_row(line: str) -> List[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]

    cells: List[str] = []
    current: List[str] = []
    i = 0
    while i < len(line):
        if line[i] == "\\" and i + 1 < len(line) and line[i + 1] == "|":
            current.append("|")
            i += 2
        elif line[i] == "|":
            cells.append("".join(current).strip())
            current = []
            i += 1
        else:
            current.append(line[i])
            i += 1
    cells.append("".join(current).strip())
    return cells


def parse_table(
    lines: List[str], i: int, footnotes: Optional[Footnotes]
) -> Tuple[Element, int]:
    header_cells = split_table_row(lines[i])
    separator_cells = split_table_row(lines[i + 1])
    i += 2  # header and separator
    column_count = len(header_cells)

    body_rows: List[List[str]] = []
    while i < len(lines):
        line = lines[i]
        if not line.strip() or "|" not in line:
            break
        if is_table_separator(line):
            i += 1
            continue
        row = split_table_row(line)
        if len(row) < column_count:
            row.extend([""] * (column_count - len(row)))
        elif len(row) > column_count:
            row = row[:column_count]
        body_rows.append(row)
        i += 1

    def make_cell(tag: str, content: str) -> Element:
        return Element(
            tag, parse_inline(content, footnotes),
            attrs=[("align", "center")],
        )

    header_row = Element(
        "tr",
        [make_cell("th", cell) for cell in header_cells],
    )
    table_children: List[object] = [Element("thead", [header_row])]
    if body_rows:
        body_trs = [
            Element("tr", [make_cell("td", cell) for cell in row])
            for row in body_rows
        ]
        table_children.append(Element("tbody", body_trs))

    return Element("table", table_children), i


def parse_list(
    lines: List[str], i: int, footnotes: Optional[Footnotes]
) -> Tuple[Element, int]:
    first = _LIST_RE.match(lines[i])
    assert first is not None
    base = len(first.group(1))
    ordered = first.group(2)[0].isdigit()
    ordered_start = int(re.match(r"\d+", first.group(2)).group(0)) if ordered else 1
    items: List[ListItem] = []

    while i < len(lines):
        match = _LIST_RE.match(lines[i])
        if match is None:
            break
        indent = len(match.group(1))
        this_ordered = match.group(2)[0].isdigit()
        if indent != base or this_ordered != ordered:
            break

        marker = match.group(2)
        content = match.group(4)
        content_indent = indent + len(marker) + len(match.group(3))

        task: Optional[str] = None
        task_match = _TASK_RE.match(content)
        if task_match is not None:
            task = "checked" if task_match.group(1).lower() == "x" else "unchecked"
            content = task_match.group(2) or ""

        item_lines = [content]
        i += 1

        while i < len(lines):
            line = lines[i]
            if not line.strip():
                j = i + 1
                while j < len(lines) and not lines[j].strip():
                    j += 1
                if j >= len(lines):
                    i = j
                    break

                nxt = lines[j]
                next_match = _LIST_RE.match(nxt)
                if next_match is not None:
                    next_indent = len(next_match.group(1))
                    next_ordered = next_match.group(2)[0].isdigit()
                    if next_indent == base:
                        i = j
                        break
                    if next_indent > base:
                        item_lines.extend([""] * (j - i))
                        i = j
                        continue
                    i = j
                    break

                next_indent = len(nxt) - len(nxt.lstrip(" "))
                if next_indent > base:
                    item_lines.extend([""] * (j - i))
                    i = j
                    continue
                i = j
                break

            next_match = _LIST_RE.match(line)
            if next_match is not None:
                next_indent = len(next_match.group(1))
                if next_indent <= base:
                    break

            line_indent = len(line) - len(line.lstrip(" "))
            if line_indent <= base and _is_block_start(lines, i):
                break
            if line_indent > base:
                strip_count = min(line_indent, content_indent)
                item_lines.append(line[strip_count:])
            else:
                item_lines.append(line.strip())
            i += 1

        while item_lines and not item_lines[-1].strip():
            item_lines.pop()
        items.append(
            ListItem(item_lines, task, parse_blocks(item_lines, footnotes))
        )

    tag = "ol" if ordered else "ul"
    attrs = None
    if ordered and ordered_start != 1:
        attrs = [("start", str(ordered_start))]
    return Element(tag, items, attrs=attrs), i


def _is_block_start(lines: List[str], i: int) -> bool:
    line = lines[i]
    stripped = line.lstrip(" ")
    if line.startswith("    "):
        return True
    if _FENCE_RE.match(line):
        return True
    if _HEADING_RE.match(stripped):
        return True
    if _HR_RE.match(line):
        return True
    if stripped.startswith(">"):
        return True
    if (
        i + 1 < len(lines)
        and "|" in line
        and is_table_separator(lines[i + 1])
    ):
        return True
    if _LIST_RE.match(line):
        return True
    return False


def parse_fence(lines: List[str], i: int) -> Tuple[CodeBlock, int]:
    match = _FENCE_RE.match(lines[i])
    assert match is not None
    fence_indent = len(lines[i]) - len(lines[i].lstrip(" "))
    fence = match.group(1)
    info = match.group(2).strip()
    char = fence[0]
    length = len(fence)
    closing_re = re.compile(
        r"^ {0,3}" + re.escape(char) + "{" + str(length) + r",}\s*$"
    )

    i += 1
    code_lines: List[str] = []
    while i < len(lines) and not closing_re.match(lines[i]):
        code_line = lines[i]
        if fence_indent:
            remove = min(fence_indent, len(code_line) - len(code_line.lstrip(" ")))
            code_line = code_line[remove:]
        code_lines.append(code_line)
        i += 1
    if i < len(lines):
        i += 1

    language = info.split()[0] if info else ""
    return CodeBlock(code_lines, language), i


def parse_blockquote(
    lines: List[str], i: int, footnotes: Optional[Footnotes]
) -> Tuple[Element, int]:
    quote_lines: List[str] = []
    while i < len(lines):
        line = lines[i]
        stripped = line.lstrip(" ")
        if stripped.startswith(">"):
            content = stripped[1:]
            if content.startswith(" "):
                content = content[1:]
            quote_lines.append(content)
            i += 1
        elif (
            not line.strip()
            and i + 1 < len(lines)
            and lines[i + 1].lstrip(" ").startswith(">")
        ):
            quote_lines.append("")
            i += 1
        elif (
            quote_lines
            and line.strip()
            and not _is_block_start(lines, i)
        ):
            # Lazy paragraph continuation inside a block quote.
            quote_lines.append(line)
            i += 1
        else:
            break
    return Element("blockquote", parse_blocks(quote_lines, footnotes)), i


def parse_indented_code(lines: List[str], i: int) -> Tuple[CodeBlock, int]:
    code_lines: List[str] = []
    while i < len(lines):
        line = lines[i]
        if line.startswith("    "):
            code_lines.append(line[4:])
            i += 1
        elif not line.strip():
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and lines[j].startswith("    "):
                code_lines.extend([""] * (j - i))
                i = j
            else:
                break
        else:
            break
    while code_lines and not code_lines[-1].strip():
        code_lines.pop()
    return CodeBlock(code_lines), i


def _paragraph_text(lines: List[str]) -> str:
    parts: List[str] = []
    count = len(lines)
    for index, line in enumerate(lines):
        hard_break = line.endswith("  ") or line.rstrip().endswith("\\")
        if hard_break:
            text = line.rstrip()
            if text.endswith("\\"):
                text = text[:-1]
            parts.append(text)
            if index < count - 1:
                parts.append(BR_SENTINEL)
        else:
            parts.append(line.strip())
            if index < count - 1:
                parts.append(" ")
    return "".join(parts).strip()


def parse_blocks(
    lines: List[str], footnotes: Optional[Footnotes] = None
) -> List[object]:
    nodes: List[object] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue

        if line.startswith("    "):
            node, i = parse_indented_code(lines, i)
            nodes.append(node)
            continue

        stripped = line.lstrip(" ")

        if _FENCE_RE.match(line):
            node, i = parse_fence(lines, i)
            nodes.append(node)
            continue

        heading = _HEADING_RE.match(stripped)
        if heading is not None:
            level = len(heading.group(1))
            content = heading.group(2).strip()
            nodes.append(
                Element("h%d" % level, parse_inline(content, footnotes))
            )
            i += 1
            continue

        if (
            i + 1 < n
            and _SETEXT_RE.match(lines[i + 1])
            and not _is_block_start(lines, i)
        ):
            marker = _SETEXT_RE.match(lines[i + 1])
            assert marker is not None
            level = 1 if marker.group(1)[0] == "=" else 2
            nodes.append(
                Element("h%d" % level, parse_inline(line.strip(), footnotes))
            )
            i += 2
            continue

        if _HR_RE.match(line):
            nodes.append(Element("hr", void=True))
            i += 1
            continue

        if stripped.startswith(">"):
            node, i = parse_blockquote(lines, i, footnotes)
            nodes.append(node)
            continue

        if (
            i + 1 < n
            and "|" in line
            and is_table_separator(lines[i + 1])
        ):
            node, i = parse_table(lines, i, footnotes)
            nodes.append(node)
            continue

        if _LIST_RE.match(line):
            node, i = parse_list(lines, i, footnotes)
            nodes.append(node)
            continue

        paragraph: List[str] = []
        while i < n:
            current = lines[i]
            if not current.strip():
                break
            if paragraph and _is_block_start(lines, i):
                break
            paragraph.append(current)
            i += 1
        nodes.append(
            Element("p", parse_inline(_paragraph_text(paragraph), footnotes))
        )

    return nodes


# ---------------------------------------------------------------------------
# Footnote definition extraction
# ---------------------------------------------------------------------------

_FOOTNOTE_DEF_RE = re.compile(r"^ {0,3}\[\^([^\]]+)\]:[ \t]*(.*)$")


def extract_footnotes(
    lines: List[str],
) -> Tuple[List[str], Dict[str, str]]:
    """Remove footnote definitions from *lines* and return them separately."""
    body: List[str] = []
    definitions: Dict[str, str] = {}
    i = 0
    while i < len(lines):
        match = _FOOTNOTE_DEF_RE.match(lines[i])
        if match is None:
            body.append(lines[i])
            i += 1
            continue

        name = match.group(1)
        content_parts = [match.group(2).strip()]
        i += 1
        while i < len(lines):
            continuation = lines[i]
            if not continuation.strip():
                break
            if continuation.startswith("    ") or continuation.startswith("\t"):
                content_parts.append(continuation.strip())
                i += 1
            else:
                break
        definitions[name] = " ".join(
            part for part in content_parts if part
        ).strip()
        # Keep block separation where the definition used to be.
        body.append("")

    return body, definitions


def build_footnote_paragraphs(
    footnotes: Footnotes,
) -> List[object]:
    """Return the ``<p id="...">`` nodes for all footnote definitions."""
    # Parse definition content first: a definition may reference another one,
    # which can assign a number at this point.
    parsed: Dict[str, List[object]] = {}
    for name, content in footnotes.definitions.items():
        parsed[name] = parse_inline(content, footnotes)

    ordered_names: List[str] = [
        name for name in footnotes.order if name in footnotes.definitions
    ]
    for name in footnotes.definitions:
        if name not in footnotes.numbers:
            footnotes.reference(name)
            ordered_names.append(name)

    paragraphs: List[object] = []
    for name in ordered_names:
        number = footnotes.numbers[name]
        children: List[object] = [Text("[%d] " % number)]
        children.extend(parsed[name])
        paragraphs.append(
            Element("p", children, attrs=[("id", name)])
        )
    return paragraphs


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def convert(markdown: str) -> str:
    text = markdown.replace("\r\n", "\n").replace("\r", "\n")
    if text.startswith("\ufeff"):
        text = text[1:]
    text = text.expandtabs(4)
    lines = text.split("\n")

    body, definitions = extract_footnotes(lines)
    footnotes = Footnotes(definitions)

    nodes = parse_blocks(body, footnotes)
    nodes.extend(build_footnote_paragraphs(footnotes))

    out: List[str] = []
    for node in nodes:
        render_block(node, 0, out)
    return "\n".join(out)


def main() -> int:
    markdown = sys.stdin.read()
    html = convert(markdown)
    if html:
        sys.stdout.write(html + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
