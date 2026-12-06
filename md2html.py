#!/usr/bin/env python3
"""A small, dependency-free Markdown to HTML converter.

Reads Markdown from stdin and writes the generated HTML to stdout.
Only the Python standard library is used.
"""

import re
import sys

# ---------------------------------------------------------------------------
# Escaping helpers
# ---------------------------------------------------------------------------


def escape_html(text):
    """Escape text so it can safely be placed in HTML content."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def escape_attr(text):
    """Escape a value that will be used inside a double-quoted attribute."""
    return escape_html(text).replace("'", "&#39;")


# ---------------------------------------------------------------------------
# Inline rendering
# ---------------------------------------------------------------------------

_CODE_SPAN_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
_IMAGE_RE = re.compile(
    r"!\[([^\]]*)\]\(\s*([^\s)]+)(?:\s+[\"'](.*?)[\"'])?\s*\)"
)
_LINK_RE = re.compile(
    r"\[([^\]]+)\]\(\s*([^\s)]+)(?:\s+[\"'](.*?)[\"'])?\s*\)"
)
_TRIPLE_STAR_RE = re.compile(r"\*\*\*(?!\s)(.+?)(?<!\s)\*\*\*", re.S)
_TRIPLE_UNDER_RE = re.compile(r"(?<!\w)___(?!\s)(.+?)(?<!\s)___(?!\w)", re.S)
_STRONG_STAR_RE = re.compile(r"\*\*(.+?)\*\*", re.S)
_STRONG_UNDER_RE = re.compile(r"(?<!\w)__(?!\s)(.+?)(?<!\s)__(?!\w)", re.S)
_EM_STAR_RE = re.compile(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", re.S)
_EM_UNDER_RE = re.compile(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)", re.S)
_STRIKE_RE = re.compile(r"~~(.+?)~~", re.S)
_HARD_BREAK_RE = re.compile(r"(?: {2,}|\\)\n")


def render_inline(text):
    """Render inline Markdown constructs inside a block of text."""
    placeholders = {}

    def stash(html):
        key = "\x00{}\x00".format(len(placeholders))
        placeholders[key] = html
        return key

    # Code spans must be protected before any other inline processing.
    def code_span(match):
        code = match.group(2)
        # A single surrounding space is stripped, per CommonMark.
        if len(code) >= 2 and code.startswith(" ") and code.endswith(" "):
            code = code[1:-1]
        elif len(code) >= 1 and code.startswith(" "):
            code = code[1:]
        return stash("<code>{}</code>".format(escape_html(code)))

    text = _CODE_SPAN_RE.sub(code_span, text)

    # Images and links are stashed so their generated markup is not escaped
    # and so emphasis markers in URLs are not interpreted.
    def image(match):
        alt, url, title = match.group(1), match.group(2), match.group(3)
        title_attr = ' title="{}"'.format(escape_attr(title)) if title else ""
        return stash(
            '<img src="{}" alt="{}"{} />'.format(
                escape_attr(url), escape_attr(alt), title_attr
            )
        )

    def link(match):
        label, url, title = match.group(1), match.group(2), match.group(3)
        title_attr = ' title="{}"'.format(escape_attr(title)) if title else ""
        return stash(
            '<a href="{}"{}>{}</a>'.format(
                escape_attr(url), title_attr, render_inline(label)
            )
        )

    text = _IMAGE_RE.sub(image, text)
    text = _LINK_RE.sub(link, text)

    # Escape everything that remains, then apply emphasis.
    text = escape_html(text)

    # Strong before emphasis so ***text*** becomes <strong><em>text</em></strong>.
    text = _TRIPLE_STAR_RE.sub(r"<strong><em>\1</em></strong>", text)
    text = _TRIPLE_UNDER_RE.sub(r"<strong><em>\1</em></strong>", text)
    text = _STRONG_STAR_RE.sub(r"<strong>\1</strong>", text)
    text = _STRONG_UNDER_RE.sub(r"<strong>\1</strong>", text)
    text = _EM_STAR_RE.sub(r"<em>\1</em>", text)
    text = _EM_UNDER_RE.sub(r"<em>\1</em>", text)
    text = _STRIKE_RE.sub(r"<del>\1</del>", text)

    # Two trailing spaces or a trailing backslash make a hard line break.
    text = _HARD_BREAK_RE.sub("<br />\n", text)

    for key, value in placeholders.items():
        text = text.replace(key, value)

    return text


# ---------------------------------------------------------------------------
# Block recognition helpers
# ---------------------------------------------------------------------------

_FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})\s*([^\s`]*)\s*$")
_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.*)$")
_HR_RE = re.compile(r"^\s{0,3}(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})$")
_BLOCKQUOTE_RE = re.compile(r"^\s{0,3}>\s?(.*)$")
_LIST_ITEM_RE = re.compile(r"^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$")
_TABLE_SEPARATOR_CELL_RE = re.compile(r"^:?-+:?$")
_INDENTED_CODE_RE = re.compile(r"^(?: {4}|\t)")


def _is_blank(line):
    return line.strip() == ""


def _split_table_row(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [cell.strip() for cell in line.split("|")]


def _is_table_separator(line):
    if "|" not in line:
        return False
    cells = _split_table_row(line)
    if not cells:
        return False
    return all(_TABLE_SEPARATOR_CELL_RE.match(cell) for cell in cells)


def _is_table_start(lines, index):
    return (
        index + 1 < len(lines)
        and "|" in lines[index]
        and _is_table_separator(lines[index + 1])
    )


def _starts_block(lines, index):
    """Return True when *lines[index]* begins a non-paragraph block."""
    line = lines[index]
    return bool(
        _is_blank(line)
        or _FENCE_RE.match(line)
        or _HEADING_RE.match(line)
        or _HR_RE.match(line)
        or _BLOCKQUOTE_RE.match(line)
        or _LIST_ITEM_RE.match(line)
        or _is_table_start(lines, index)
    )


# ---------------------------------------------------------------------------
# Block rendering
# ---------------------------------------------------------------------------


def _render_fenced_code(lines, index):
    opening = _FENCE_RE.match(lines[index])
    fence_char = opening.group(1)[0]
    fence_length = len(opening.group(1))
    language = opening.group(2)

    body = []
    index += 1
    closing_re = re.compile(
        r"^\s{0,3}" + re.escape(fence_char) + "{" + str(fence_length) + r",}\s*$"
    )
    while index < len(lines) and not closing_re.match(lines[index]):
        body.append(lines[index])
        index += 1
    if index < len(lines):
        index += 1  # consume the closing fence

    class_attr = (
        ' class="language-{}"'.format(escape_attr(language)) if language else ""
    )
    content = "\n".join(body)
    if body:
        content += "\n"
    html = "<pre><code{}>{}</code></pre>".format(class_attr, escape_html(content))
    return html, index


def _render_indented_code(lines, index):
    body = []
    while index < len(lines):
        line = lines[index]
        if _INDENTED_CODE_RE.match(line):
            if line.startswith("\t"):
                body.append(line[1:])
            else:
                body.append(line[4:])
            index += 1
        elif _is_blank(line):
            body.append("")
            index += 1
        else:
            break

    # Drop trailing blank lines from the code block.
    while body and body[-1] == "":
        body.pop()
        # A blank line that was consumed should not swallow following content.
    content = "\n".join(body)
    if body:
        content += "\n"
    return "<pre><code>{}</code></pre>".format(escape_html(content)), index


def _render_heading(line):
    match = _HEADING_RE.match(line)
    level = len(match.group(1))
    text = match.group(2).strip()
    # Optional closing sequence of hashes.
    text = re.sub(r"\s+#+\s*$", "", text)
    return "<h{0}>{1}</h{0}>".format(level, render_inline(text))


def _render_blockquote(lines, index):
    quote_lines = []
    while index < len(lines):
        match = _BLOCKQUOTE_RE.match(lines[index])
        if match:
            quote_lines.append(match.group(1))
            index += 1
        elif _is_blank(lines[index]):
            break
        else:
            break
    inner = parse_blocks(quote_lines)
    return "<blockquote>\n{}\n</blockquote>".format(inner), index


def _render_table(lines, index):
    header_cells = _split_table_row(lines[index])
    separator_cells = _split_table_row(lines[index + 1])
    index += 2

    alignments = []
    for cell in separator_cells:
        if cell.startswith(":") and cell.endswith(":"):
            alignments.append("center")
        elif cell.endswith(":"):
            alignments.append("right")
        elif cell.startswith(":"):
            alignments.append("left")
        else:
            alignments.append(None)

    def cell_attr(column):
        alignment = alignments[column] if column < len(alignments) else None
        return ' style="text-align: {}"'.format(alignment) if alignment else ""

    def render_row(cells, tag):
        rendered = []
        for column in range(len(header_cells)):
            value = cells[column] if column < len(cells) else ""
            rendered.append(
                "<{0}{1}>{2}</{0}>".format(tag, cell_attr(column), render_inline(value))
            )
        return "<tr>{}</tr>".format("".join(rendered))

    body_rows = []
    while index < len(lines) and not _is_blank(lines[index]) and "|" in lines[index]:
        body_rows.append(_split_table_row(lines[index]))
        index += 1

    parts = ["<table>", "<thead>", render_row(header_cells, "th"), "</thead>"]
    if body_rows:
        parts.append("<tbody>")
        for row in body_rows:
            parts.append(render_row(row, "td"))
        parts.append("</tbody>")
    parts.append("</table>")
    return "\n".join(parts), index


def _render_list(lines, start):
    first = _LIST_ITEM_RE.match(lines[start])
    base_indent = len(first.group(1))
    ordered = first.group(2)[0].isdigit()

    items = []
    index = start
    total = len(lines)

    while index < total:
        match = _LIST_ITEM_RE.match(lines[index])
        if not match:
            break
        indent = len(match.group(1))
        marker = match.group(2)
        if indent != base_indent or marker[0].isdigit() != ordered:
            break

        content_indent = indent + len(marker) + 1
        item_lines = [match.group(3)]
        index += 1

        while index < total:
            line = lines[index]

            if _is_blank(line):
                lookahead = index
                while lookahead < total and _is_blank(lines[lookahead]):
                    lookahead += 1
                if lookahead < total:
                    next_match = _LIST_ITEM_RE.match(lines[lookahead])
                    if next_match and len(next_match.group(1)) == base_indent:
                        index = lookahead
                        break
                    next_indent = len(lines[lookahead]) - len(
                        lines[lookahead].lstrip(" ")
                    )
                    if next_indent > base_indent:
                        item_lines.append("")
                        index += 1
                        continue
                break

            next_match = _LIST_ITEM_RE.match(line)
            if next_match and len(next_match.group(1)) <= base_indent:
                break

            leading = len(line) - len(line.lstrip(" "))
            if leading > indent:
                strip_count = min(content_indent, leading)
                item_lines.append(line[strip_count:])
                index += 1
            else:
                # Lazy continuation line belonging to the current item.
                item_lines.append(line.strip())
                index += 1

        item_html = parse_blocks(item_lines, tight=True)
        items.append("<li>{}</li>".format(item_html))

        # Skip blank lines before a sibling item.
        while index < total and _is_blank(lines[index]):
            lookahead = index
            while lookahead < total and _is_blank(lines[lookahead]):
                lookahead += 1
            if lookahead < total:
                next_match = _LIST_ITEM_RE.match(lines[lookahead])
                if next_match and len(next_match.group(1)) == base_indent:
                    index = lookahead
                    break
            break

    if ordered:
        start_number = int(re.match(r"\d+", first.group(2)).group())
        open_tag = '<ol start="{}">'.format(start_number) if start_number != 1 else "<ol>"
        close_tag = "</ol>"
    else:
        open_tag, close_tag = "<ul>", "</ul>"

    return "{}\n{}\n{}".format(open_tag, "\n".join(items), close_tag), index


def _render_paragraph(lines):
    text = "\n".join(line.lstrip() for line in lines)
    return "<p>{}</p>".format(render_inline(text))


def parse_blocks(lines, tight=False):
    """Convert a list of input lines into HTML blocks."""
    blocks = []
    index = 0
    total = len(lines)

    while index < total:
        line = lines[index]

        if _is_blank(line):
            index += 1
            continue

        fence = _FENCE_RE.match(line)
        if fence:
            html, index = _render_fenced_code(lines, index)
            blocks.append(html)
            continue

        heading = _HEADING_RE.match(line)
        if heading:
            blocks.append(_render_heading(line))
            index += 1
            continue

        if _HR_RE.match(line):
            blocks.append("<hr />")
            index += 1
            continue

        if _BLOCKQUOTE_RE.match(line):
            html, index = _render_blockquote(lines, index)
            blocks.append(html)
            continue

        if _LIST_ITEM_RE.match(line):
            html, index = _render_list(lines, index)
            blocks.append(html)
            continue

        if _is_table_start(lines, index):
            html, index = _render_table(lines, index)
            blocks.append(html)
            continue

        if _INDENTED_CODE_RE.match(line):
            html, index = _render_indented_code(lines, index)
            blocks.append(html)
            continue

        # Paragraph: consume lines until a blank line or another block begins.
        paragraph_lines = [line]
        index += 1
        while index < total and not _starts_block(lines, index):
            paragraph_lines.append(lines[index])
            index += 1

        paragraph = _render_paragraph(paragraph_lines)
        if tight:
            # In tight list items CommonMark omits the paragraph wrapper.
            paragraph = paragraph[3:-4]
        blocks.append(paragraph)

    return "\n".join(blocks)


def markdown_to_html(text):
    """Convert a Markdown string to an HTML string."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    return parse_blocks(lines)


def main():
    source = sys.stdin.read()
    html = markdown_to_html(source)
    if html:
        sys.stdout.write(html + "\n")


if __name__ == "__main__":
    main()
