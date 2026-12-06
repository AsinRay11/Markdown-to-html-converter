"""Black-box tests for ``markdown_to_html.py``.

The converter is always started as a separate process and fed Markdown on
stdin.  The tests therefore exercise the same interface a user uses and do not
import or call any internal conversion function.
"""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("markdown_to_html.py")


def convert(markdown: str) -> str:
    """Run the converter on *markdown* and return its stdout."""

    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=markdown,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(
            f"converter exited with {result.returncode}: {result.stderr}"
        )
    if result.stderr:
        raise AssertionError(f"converter wrote to stderr: {result.stderr}")
    return result.stdout


class MarkdownToHtmlBlackBoxTests(unittest.TestCase):
    def test_empty_input_produces_no_output(self) -> None:
        self.assertEqual(convert(""), "")

    def test_headings(self) -> None:
        markdown = "# One\n## Two\n### Three\n"
        expected = "<h1>One</h1>\n<h2>Two</h2>\n<h3>Three</h3>\n"
        self.assertEqual(convert(markdown), expected)

    def test_paragraph_with_inline_formatting(self) -> None:
        markdown = (
            "This is *italic*, **bold**, ***both***, `code`, "
            "and ~~deleted~~.\n"
        )
        expected = (
            "<p>This is <em>italic</em>, <strong>bold</strong>, "
            "<strong><em>both</em></strong>, <code>code</code>, and "
            "<del>deleted</del>.</p>\n"
        )
        self.assertEqual(convert(markdown), expected)

    def test_html_special_characters_are_escaped(self) -> None:
        markdown = '5 < 6 & 7 > 2\n\n<script>alert("x")</script>\n'
        expected = (
            "<p>5 &lt; 6 &amp; 7 &gt; 2</p>\n"
            '<p>&lt;script&gt;alert("x")&lt;/script&gt;</p>\n'
        )
        self.assertEqual(convert(markdown), expected)

    def test_links_and_images(self) -> None:
        markdown = (
            "[x](https://a.b) and ![x](picture.png)\n\n"
            "[Example](https://example.com)\n"
        )
        expected = (
            '<p><a href="https://a.b">x</a> and '
            '<img src="picture.png" alt="x"></p>\n'
            "<p>\n"
            '\t<a href="https://example.com">Example</a></p>\n'
        )
        self.assertEqual(convert(markdown), expected)

    def test_long_nested_element_moves_to_its_own_indented_line(self) -> None:
        markdown = (
            "A [short](https://a.b) link followed by a "
            "[much longer link label](https://example.com/very/long/path).\n"
        )
        expected = (
            '<p>A <a href="https://a.b">short</a> link followed by a\n'
            '\t<a href="https://example.com/very/long/path">'
            "much longer link label</a>.</p>\n"
        )
        self.assertEqual(convert(markdown), expected)

    def test_unordered_list_with_nested_list(self) -> None:
        markdown = "- one\n- two\n  - nested\n- three\n"
        expected = (
            "<ul>\n"
            "\t<li>one</li>\n"
            "\t<li>two\n"
            "\t\t<ul>\n"
            "\t\t\t<li>nested</li>\n"
            "\t\t</ul>\n"
            "\t</li>\n"
            "\t<li>three</li>\n"
            "</ul>\n"
        )
        self.assertEqual(convert(markdown), expected)

    def test_ordered_list_keeps_its_start_number(self) -> None:
        markdown = "3. three\n4. four\n"
        expected = (
            '<ol start="3">\n'
            "\t<li>three</li>\n"
            "\t<li>four</li>\n"
            "</ol>\n"
        )
        self.assertEqual(convert(markdown), expected)

    def test_blockquote(self) -> None:
        markdown = "> A **quote**\n> continues here.\n"
        expected = (
            "<blockquote>\n"
            "\t<p>A <strong>quote</strong> continues here.</p>\n"
            "</blockquote>\n"
        )
        self.assertEqual(convert(markdown), expected)

    def test_fenced_code_block(self) -> None:
        markdown = '```python\nprint("hi")\nprint("bye")\n```\n'
        expected = (
            "<pre>\n"
            '<code class="language-python">print("hi")\n'
            'print("bye")</code>\n'
            "</pre>\n"
        )
        self.assertEqual(convert(markdown), expected)

    def test_horizontal_rule_and_hard_line_break(self) -> None:
        markdown = "line one  \nline two\n\n---\n"
        expected = "<p>line one<br>line two</p>\n<hr>\n"
        self.assertEqual(convert(markdown), expected)

    def test_soft_line_break_becomes_a_space(self) -> None:
        markdown = "first line\nsecond line\n"
        self.assertEqual(
            convert(markdown), "<p>first line second line</p>\n"
        )

    def test_setext_heading(self) -> None:
        markdown = "Title\n=====\n\nSubtitle\n--------\n"
        expected = "<h1>Title</h1>\n<h2>Subtitle</h2>\n"
        self.assertEqual(convert(markdown), expected)

    def test_table(self) -> None:
        markdown = (
            "| Left | Right |\n"
            "| :--- | ---: |\n"
            "| 1 | 2 |\n"
        )
        expected = (
            "<table>\n"
            "\t<thead>\n"
            "\t\t<tr>\n"
            '\t\t\t<th align="left">Left</th>\n'
            '\t\t\t<th align="right">Right</th>\n'
            "\t\t</tr>\n"
            "\t</thead>\n"
            "\t<tbody>\n"
            "\t\t<tr>\n"
            '\t\t\t<td align="left">1</td>\n'
            '\t\t\t<td align="right">2</td>\n'
            "\t\t</tr>\n"
            "\t</tbody>\n"
            "</table>\n"
        )
        self.assertEqual(convert(markdown), expected)

    def test_short_inline_elements_stay_on_the_parent_line(self) -> None:
        markdown = "Short **bold** and `code`.\n"
        expected = "<p>Short <strong>bold</strong> and <code>code</code>.</p>\n"
        self.assertEqual(convert(markdown), expected)

    def test_nested_elements_use_one_tab_per_level(self) -> None:
        markdown = "> - item\n"
        expected = (
            "<blockquote>\n"
            "\t<ul>\n"
            "\t\t<li>item</li>\n"
            "\t</ul>\n"
            "</blockquote>\n"
        )
        self.assertEqual(convert(markdown), expected)


if __name__ == "__main__":
    unittest.main()
