#!/usr/bin/env python3
"""A small, dependency-free Markdown to HTML converter.

The program reads Markdown from standard input and writes an HTML fragment to
standard output::

    python md2html.py < input.md > output.html

Supported syntax
----------------
* ATX (``# Heading``) and Setext (underlined) headings
* Paragraphs, soft line breaks and hard line breaks
* Emphasis (``*``/``_``), strong emphasis, and strikethrough (``~~``)
* Inline code spans and fenced/indented code blocks
* Links, images, reference-free autolinks
* Ordered, unordered and nested lists
* Block quotes
* Horizontal rules
* Pipe tables (GFM style)

The conversion is implemented from scratch; no Markdown library is used.
"""

from __future__ import annotations

import html
import re
import sys
import unicodedata

__all__ = ["convert", "markdown_to_html", "main"]


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

_ESCAPABLE = set("\\`*_{}[]()#+-.!>|~\"'")

# Characters that stop a run of "ordinary" inline text.
_INLINE_SPECIAL = set("\\`![]<*_~\n")

_AUTOLINK_RE = re.compile(
    r"<((?:https?://|ftp://|mailto:)[^<>\s]+|[^<>\s@]+@[^<>\s]+\.[^<>\s]+)>"
)

_FENCE_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")
_ATX_RE = re.compile(r"^( {0,3})(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
_SETEXT_RE = re.compile(r"^( {0,3})(=+|-+)[ \t]*$")
_HR_RE = re.compile(
    r"^( {0,3})(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$"
)
_BLOCKQUOTE_RE = re.compile(r"^( {0,3})>[ \t]?(.*)$")
_LIST_RE = re.compile(r"^( *)([-*+]|[0-9]{1,9}[.)])([ \t]+)(.*)$")
_TABLE_SEP_RE = re.compile(
    r"^ {0,3}\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$"
)


def _escape_text(value: str) -> str:
    """Escape text for use in HTML body content."""
    return html.escape(value, quote=False)


def _escape_attr(value: str) -> str:
    """Escape text for use in an HTML attribute."""
    return html.escape(value, quote=True)


def _is_punctuation(char: str) -> bool:
    if not char:
        return False
    return unicodedata.category(char).startswith("P")


# ---------------------------------------------------------------------------
# Inline parsing
# ---------------------------------------------------------------------------

def render_inline(text: str) -> str:
    """Render inline Markdown (emphasis, code, links, ...) to HTML."""
    store: list[str] = []

    def protect(fragment: str) -> str:
        store.append(fragment)
        return f"\x00{len(store) - 1}\x01"

    masked = _mask_inline(text, protect)
    rendered = _render_emphasis(masked)
    for index, fragment in enumerate(store):
        rendered = rendered.replace(f"\x00{index}\x01", fragment)
    return rendered


def _mask_inline(text: str, protect) -> str:
    """Replace atomic inline constructs with placeholders.

    Code spans, escapes, images, links and autolinks are parsed first so that
    their contents cannot take part in emphasis parsing or be HTML-escaped a
    second time.  Each construct is rendered immediately and stored by
    ``protect``.
    """
    out: list[str] = []
    i = 0
    n = len(text)

    while i < n:
        char = text[i]

        if char == "\\":
            if i + 1 < n and text[i + 1] in _ESCAPABLE:
                out.append(protect(_escape_text(text[i + 1])))
                i += 2
            else:
                out.append("\\")
                i += 1
            continue

        if char == "`":
            j = i
            while j < n and text[j] == "`":
                j += 1
            ticks = j - i
            close = _find_code_span_end(text, j, n, ticks)
            if close is None:
                out.append("`" * ticks)
                i = j
            else:
                code = text[j:close].replace("\n", " ")
                if (
                    len(code) >= 2
                    and code.startswith(" ")
                    and code.endswith(" ")
                    and code.strip(" ")
                ):
                    code = code[1:-1]
                out.append(protect("<code>" + _escape_text(code) + "</code>"))
                i = close + ticks
            continue

        if char == "!" and i + 1 < n and text[i + 1] == "[":
            link = _parse_link(text, i + 1, n)
            if link is None:
                out.append("!")
                i += 1
            else:
                label, url, title, after = link
                alt = _plain_text(label)
                fragment = (
                    '<img src="' + _escape_attr(url) + '" alt="' + _escape_attr(alt) + '"'
                )
                if title is not None:
                    fragment += ' title="' + _escape_attr(title) + '"'
                fragment += " />"
                out.append(protect(fragment))
                i = after
            continue

        if char == "[":
            link = _parse_link(text, i, n)
            if link is None:
                out.append("[")
                i += 1
            else:
                label, url, title, after = link
                fragment = '<a href="' + _escape_attr(url) + '"'
                if title is not None:
                    fragment += ' title="' + _escape_attr(title) + '"'
                fragment += ">" + render_inline(label) + "</a>"
                out.append(protect(fragment))
                i = after
            continue

        if char == "<":
            match = _AUTOLINK_RE.match(text, i)
            if match is None:
                out.append("<")
                i += 1
            else:
                target = match.group(1)
                href = target
                if "@" in target and "://" not in target and not target.startswith("mailto:"):
                    href = "mailto:" + target
                out.append(
                    protect(
                        '<a href="' + _escape_attr(href) + '">'
                        + _escape_text(target)
                        + "</a>"
                    )
                )
                i = match.end()
            continue

        out.append(char)
        i += 1

    return "".join(out)


def _find_code_span_end(text: str, start: int, end: int, ticks: int):
    i = start
    while i < end:
        if text[i] == "`":
            j = i
            while j < end and text[j] == "`":
                j += 1
            if j - i == ticks:
                return i
            i = j
        else:
            i += 1
    return None


def _parse_link(text: str, i: int, end: int):
    """Parse ``[label](destination "title")`` starting at ``text[i] == '['``."""
    depth = 0
    j = i
    while j < end:
        char = text[j]
        if char == "\\":
            j += 2
            continue
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                break
        j += 1

    if j >= end:
        return None

    label = text[i + 1 : j]
    k = j + 1
    if k >= end or text[k] != "(":
        return None

    m = k + 1
    depth = 1
    while m < end:
        char = text[m]
        if char == "\\":
            m += 2
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                break
        m += 1

    if m >= end:
        return None

    destination = text[k + 1 : m].strip()
    url, title = _split_destination(destination)
    return label, url, title, m + 1


def _split_destination(destination: str):
    if not destination:
        return "", None

    if destination.startswith("<"):
        close = destination.find(">")
        if close != -1:
            url = destination[1:close]
            rest = destination[close + 1 :].strip()
            return url, _unquote_title(rest)

    parts = destination.split(None, 1)
    url = parts[0]
    title = _unquote_title(parts[1]) if len(parts) > 1 else None
    return url, title


def _unquote_title(value: str):
    if not value:
        return None
    if len(value) >= 2 and (
        (value.startswith('"') and value.endswith('"'))
        or (value.startswith("'") and value.endswith("'"))
        or (value.startswith("(") and value.endswith(")"))
    ):
        return value[1:-1]
    return value


def _plain_text(text: str) -> str:
    """Rough plain-text version of inline Markdown, used for image alt text."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = text.replace("`", "")
    text = re.sub(r"(\*{1,3}|_{1,3}|~~)(.+?)\1", r"\2", text)
    return text


def _render_emphasis(masked: str) -> str:
    """Apply CommonMark-style delimiter matching to the masked inline text."""
    tokens = _tokenize_delimiters(masked)

    i = 0
    while i < len(tokens):
        token = tokens[i]
        if not (
            token["type"] == "delim"
            and token["can_close"]
            and token["count"] > 0
        ):
            i += 1
            continue

        opener_index = i - 1
        opener = None
        while opener_index >= 0:
            candidate = tokens[opener_index]
            if (
                candidate["type"] == "delim"
                and candidate["char"] == token["char"]
                and candidate["can_open"]
                and candidate["count"] > 0
            ):
                if token["char"] == "~" and (
                    candidate["count"] < 2 or token["count"] < 2
                ):
                    opener_index -= 1
                    continue
                # "Rule of three" from CommonMark, only for * and _.
                if token["char"] != "~" and (
                    candidate["can_close"] or token["can_open"]
                ):
                    total = candidate["count"] + token["count"]
                    if total % 3 == 0 and not (
                        candidate["count"] % 3 == 0 and token["count"] % 3 == 0
                    ):
                        opener_index -= 1
                        continue
                opener = candidate
                break
            opener_index -= 1

        if opener is None:
            i += 1
            continue

        if token["char"] == "~":
            use = 2
            tag_open, tag_close = "<del>", "</del>"
        elif opener["count"] >= 2 and token["count"] >= 2:
            use = 2
            tag_open, tag_close = "<strong>", "</strong>"
        else:
            use = 1
            tag_open, tag_close = "<em>", "</em>"

        opener["count"] -= use
        token["count"] -= use

        tokens.insert(i, {"type": "tag", "value": tag_close})
        tokens.insert(opener_index + 1, {"type": "tag", "value": tag_open})
        i += 2  # the closer moved right by the two inserted tags

    parts: list[str] = []
    for token in tokens:
        if token["type"] == "text":
            parts.append(_escape_text(token["value"]))
        elif token["type"] == "tag":
            parts.append(token["value"])
        elif token["count"] > 0:
            parts.append(_escape_text(token["char"] * token["count"]))
    return "".join(parts)


def _tokenize_delimiters(text: str):
    tokens: list[dict] = []
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            tokens.append({"type": "text", "value": "".join(buffer)})
            buffer.clear()

    i = 0
    n = len(text)
    while i < n:
        char = text[i]
        if char in "*_~":
            j = i
            while j < n and text[j] == char:
                j += 1

            previous = text[i - 1] if i > 0 else " "
            following = text[j] if j < n else " "

            previous_space = previous.isspace()
            following_space = following.isspace()
            previous_punct = _is_punctuation(previous)
            following_punct = _is_punctuation(following)

            left_flanking = (not following_space) and (
                not following_punct or previous_space or previous_punct
            )
            right_flanking = (not previous_space) and (
                not previous_punct or following_space or following_punct
            )

            if char == "_":
                can_open = left_flanking and (
                    not right_flanking or previous_punct
                )
                can_close = right_flanking and (
                    not left_flanking or following_punct
                )
            else:
                can_open = left_flanking
                can_close = right_flanking

            flush()
            tokens.append(
                {
                    "type": "delim",
                    "char": char,
                    "count": j - i,
                    "can_open": can_open,
                    "can_close": can_close,
                }
            )
            i = j
            continue

        buffer.append(char)
        i += 1

    flush()
    return tokens


# ---------------------------------------------------------------------------
# Block parsing
# ---------------------------------------------------------------------------

def convert(markdown_text: str) -> str:
    """Convert a Markdown document to an HTML fragment."""
    text = markdown_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    blocks = _render_blocks(lines)
    return "\n".join(fragment for _, fragment in blocks)


markdown_to_html = convert


def _render_blocks(lines: list[str]):
    """Return a list of ``(kind, html)`` blocks for ``lines``."""
    blocks: list[tuple[str, str]] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]

        if line.strip() == "":
            i += 1
            continue

        # Fenced code block -------------------------------------------------
        match = _FENCE_RE.match(line)
        if match:
            fragment, i = _parse_fenced_code(lines, i, match)
            blocks.append(("html", fragment))
            continue

        # ATX heading -------------------------------------------------------
        match = _ATX_RE.match(line)
        if match:
            level = len(match.group(2))
            content = (match.group(3) or "").strip()
            content = re.sub(r"[ \t]+#+[ \t]*$", "", content)
            blocks.append(
                ("html", f"<h{level}>{render_inline(content)}</h{level}>")
            )
            i += 1
            continue

        # Horizontal rule ---------------------------------------------------
        if _HR_RE.match(line):
            blocks.append(("html", "<hr />"))
            i += 1
            continue

        # Block quote -------------------------------------------------------
        if _BLOCKQUOTE_RE.match(line):
            fragment, i = _parse_blockquote(lines, i)
            blocks.append(("html", fragment))
            continue

        # List --------------------------------------------------------------
        marker = _list_marker(line)
        if marker is not None and marker["indent"] <= 3:
            fragment, i = _parse_list(lines, i, marker)
            blocks.append(("html", fragment))
            continue

        # Indented code block ----------------------------------------------
        if line.startswith("    ") or line.startswith("\t"):
            fragment, i = _parse_indented_code(lines, i)
            blocks.append(("html", fragment))
            continue

        # Pipe table --------------------------------------------------------
        if (
            "|" in line
            and i + 1 < n
            and _TABLE_SEP_RE.match(lines[i + 1])
        ):
            fragment, i = _parse_table(lines, i)
            blocks.append(("html", fragment))
            continue

        # Paragraph / Setext heading ---------------------------------------
        fragment, i = _parse_paragraph(lines, i)
        if fragment is not None:
            kind, value = fragment
            blocks.append((kind, value))

    return blocks


def _parse_fenced_code(lines: list[str], i: int, match):
    indent = len(match.group(1))
    fence = match.group(2)
    info = match.group(3).strip()
    char = fence[0]
    length = len(fence)
    i += 1

    content: list[str] = []
    closing = re.compile(
        r"^ {0,3}" + re.escape(char) + "{" + str(length) + r",}[ \t]*$"
    )
    n = len(lines)
    while i < n:
        line = lines[i]
        if closing.match(line):
            i += 1
            break
        if indent and line.startswith(" " * indent):
            content.append(line[indent:])
        else:
            content.append(line)
        i += 1

    code = "\n".join(content)
    if content:
        code += "\n"

    language = info.split()[0] if info else ""
    attribute = (
        ' class="language-' + _escape_attr(language) + '"' if language else ""
    )
    return (
        "<pre><code" + attribute + ">" + _escape_text(code) + "</code></pre>",
        i,
    )


def _parse_indented_code(lines: list[str], i: int):
    content: list[str] = []
    n = len(lines)
    while i < n:
        line = lines[i]
        if line.startswith("    "):
            content.append(line[4:])
            i += 1
        elif line.startswith("\t"):
            content.append(line[1:])
            i += 1
        elif line.strip() == "":
            content.append("")
            i += 1
        else:
            break

    while content and content[-1] == "":
        content.pop()

    code = "\n".join(content)
    if content:
        code += "\n"
    return "<pre><code>" + _escape_text(code) + "</code></pre>", i


def _parse_blockquote(lines: list[str], i: int):
    quote_lines: list[str] = []
    n = len(lines)
    while i < n:
        match = _BLOCKQUOTE_RE.match(lines[i])
        if match:
            quote_lines.append(match.group(2))
            i += 1
            continue

        if lines[i].strip() == "":
            # A blank line ends the quote unless the quote continues after it.
            j = i
            while j < n and lines[j].strip() == "":
                j += 1
            if j < n and _BLOCKQUOTE_RE.match(lines[j]):
                quote_lines.append("")
                i = j
                continue
            break

        # Lazy continuation of a quote paragraph.
        if quote_lines and quote_lines[-1].strip() != "":
            quote_lines.append(lines[i])
            i += 1
            continue
        break

    inner = "\n".join(fragment for _, fragment in _render_blocks(quote_lines))
    return "<blockquote>\n" + inner + "\n</blockquote>", i


def _list_marker(line: str):
    match = _LIST_RE.match(line)
    if match is None:
        return None

    indent = len(match.group(1))
    marker = match.group(2)
    spaces = len(match.group(3))
    content = match.group(4)
    ordered = marker[0].isdigit()

    return {
        "indent": indent,
        "marker": marker,
        "ordered": ordered,
        "content_indent": indent + len(marker) + spaces,
        "content": content,
    }


def _starts_block(line: str) -> bool:
    """Return True when a line begins a block-level construct."""
    if (
        _FENCE_RE.match(line)
        or _ATX_RE.match(line)
        or _HR_RE.match(line)
        or _BLOCKQUOTE_RE.match(line)
    ):
        return True
    if line.startswith("    ") or line.startswith("\t"):
        return True
    marker = _list_marker(line)
    return marker is not None and marker["indent"] <= 3


def _parse_list(lines: list[str], i: int, first):
    base_indent = first["indent"]
    ordered = first["ordered"]
    items: list[list[str]] = []
    loose = False
    n = len(lines)

    while i < n:
        marker = _list_marker(lines[i])
        if marker is None:
            break
        if marker["indent"] != base_indent or marker["ordered"] != ordered:
            break

        content_indent = marker["content_indent"]
        item_lines = [marker["content"]]
        i += 1

        while i < n:
            line = lines[i]

            if line.strip() == "":
                j = i
                while j < n and lines[j].strip() == "":
                    j += 1
                if j >= n:
                    i = j
                    break

                next_line = lines[j]
                next_marker = _list_marker(next_line)
                next_indent = len(next_line) - len(next_line.lstrip(" "))

                if (
                    next_marker is not None
                    and next_marker["indent"] == base_indent
                    and next_marker["ordered"] == ordered
                ):
                    loose = True
                    i = j
                    break
                if next_indent > base_indent:
                    loose = True
                    item_lines.append("")
                    i += 1
                    continue
                i = j
                break

            current_indent = len(line) - len(line.lstrip(" "))
            if current_indent <= base_indent:
                # CommonMark allows a paragraph in a list item to continue
                # lazily (without indentation) as long as the line does not
                # start another block.
                if _starts_block(line):
                    break
                item_lines.append(line)
                i += 1
                continue

            strip_count = min(content_indent, current_indent)
            item_lines.append(line[strip_count:])
            i += 1

        items.append(item_lines)

    tag = "ol" if ordered else "ul"
    start_attribute = ""
    if ordered:
        number = int(re.match(r"\d+", first["marker"]).group(0))
        if number != 1:
            start_attribute = f' start="{number}"'

    rendered_items: list[str] = []
    for item_lines in items:
        blocks = _render_blocks(item_lines)
        if loose:
            body = "\n".join(fragment for _, fragment in blocks)
        else:
            parts: list[str] = []
            for kind, fragment in blocks:
                if kind == "paragraph":
                    match = re.match(r"^<p>(.*)</p>$", fragment, re.S)
                    parts.append(match.group(1) if match else fragment)
                else:
                    parts.append(fragment)
            body = "\n".join(parts)
        rendered_items.append("<li>" + body + "</li>")

    return (
        f"<{tag}{start_attribute}>\n"
        + "\n".join(rendered_items)
        + f"\n</{tag}>",
        i,
    )


def _parse_table(lines: list[str], i: int):
    header_cells = _split_table_row(lines[i])
    separator_cells = _split_table_row(lines[i + 1])

    alignments: list[str | None] = []
    for cell in separator_cells:
        cell = cell.strip()
        left = cell.startswith(":")
        right = cell.endswith(":")
        if left and right:
            alignments.append("center")
        elif right:
            alignments.append("right")
        elif left:
            alignments.append("left")
        else:
            alignments.append(None)

    column_count = len(header_cells)
    i += 2
    rows: list[list[str]] = []
    n = len(lines)
    while i < n:
        line = lines[i]
        if line.strip() == "" or "|" not in line:
            break
        rows.append(_split_table_row(line))
        i += 1

    def cell_attribute(index: int) -> str:
        if index < len(alignments) and alignments[index]:
            return f' style="text-align: {alignments[index]}"'
        return ""

    out = ["<table>", "<thead>", "<tr>"]
    for index, cell in enumerate(header_cells):
        out.append(
            f"<th{cell_attribute(index)}>{render_inline(cell)}</th>"
        )
    out.extend(["</tr>", "</thead>"])

    if rows:
        out.append("<tbody>")
        for row in rows:
            out.append("<tr>")
            for index in range(column_count):
                cell = row[index] if index < len(row) else ""
                out.append(
                    f"<td{cell_attribute(index)}>{render_inline(cell)}</td>"
                )
            out.append("</tr>")
        out.append("</tbody>")

    out.append("</table>")
    return "\n".join(out), i


def _split_table_row(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]

    cells: list[str] = []
    current: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        char = line[i]
        if char == "\\" and i + 1 < n:
            current.append(line[i : i + 2])
            i += 2
            continue
        if char == "|":
            cells.append("".join(current).strip())
            current = []
            i += 1
            continue
        current.append(char)
        i += 1

    cells.append("".join(current).strip())
    return cells


def _parse_paragraph(lines: list[str], i: int):
    """Parse a paragraph or a Setext heading starting at ``i``."""
    paragraph_lines = [lines[i]]
    i += 1
    n = len(lines)

    while i < n:
        line = lines[i]
        if line.strip() == "":
            break
        if (
            _FENCE_RE.match(line)
            or _ATX_RE.match(line)
            or _BLOCKQUOTE_RE.match(line)
        ):
            break

        marker = _list_marker(line)
        if marker is not None and marker["indent"] <= 3:
            break

        if (
            "|" in line
            and i + 1 < n
            and _TABLE_SEP_RE.match(lines[i + 1])
        ):
            break

        # Setext underlines must be checked before horizontal rules so that
        # "Title\n---" becomes a level-two heading rather than a rule.
        setext = _SETEXT_RE.match(line)
        if setext:
            text = " ".join(part.strip() for part in paragraph_lines).strip()
            level = 1 if setext.group(2)[0] == "=" else 2
            return (
                ("html", f"<h{level}>{render_inline(text)}</h{level}>"),
                i + 1,
            )

        if _HR_RE.match(line):
            break

        paragraph_lines.append(line)
        i += 1

    return ("paragraph", _render_paragraph(paragraph_lines)), i


def _render_paragraph(lines: list[str]) -> str:
    """Render paragraph lines, preserving soft and hard line breaks.

    Inline constructs may span lines within a paragraph, so the lines are
    joined with newlines before inline parsing.  Hard breaks are marked with a
    private sentinel that is turned into ``<br />`` afterwards.
    """
    pieces: list[str] = []
    last = len(lines) - 1

    for index, raw_line in enumerate(lines):
        text = raw_line.rstrip("\n")
        hard_break = False

        if index != last:
            if text.endswith("  "):
                hard_break = True
                text = text.rstrip()
            elif text.endswith("\\") and not text.endswith("\\\\"):
                hard_break = True
                text = text[:-1]
            else:
                text = text.rstrip()
        else:
            text = text.rstrip()

        pieces.append(text + ("\x02" if hard_break else ""))

    rendered = render_inline("\n".join(pieces))
    rendered = rendered.replace("\x02\n", "<br />\n")
    return "<p>" + rendered + "</p>"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    data = sys.stdin.read()
    result = convert(data)
    if result:
        sys.stdout.write(result + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
