#!/usr/bin/env python3
"""Blackbox tests for md2html.py.

The tests invoke the converter as a separate process, pass Markdown on stdin
and compare the complete stdout with the expected HTML.
"""

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PROGRAM = os.path.join(HERE, "md2html.py")


def convert(markdown: str) -> str:
    result = subprocess.run(
        [sys.executable, PROGRAM],
        input=markdown,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError("converter failed: " + result.stderr)
    return result.stdout


class ConverterBlackboxTests(unittest.TestCase):
    def assert_html(self, markdown: str, expected: str) -> None:
        self.assertEqual(convert(markdown), expected)

    def test_empty_input(self) -> None:
        self.assert_html("", "")

    def test_paragraph(self) -> None:
        self.assert_html(
            "Hello world\n",
            "<p>\n\tHello world\n</p>\n",
        )

    def test_multiple_paragraphs(self) -> None:
        self.assert_html(
            "One\n\nTwo\n",
            "<p>\n\tOne\n</p>\n<p>\n\tTwo\n</p>\n",
        )

    def test_heading(self) -> None:
        self.assert_html(
            "## Title\n",
            "<h2>\n\tTitle\n</h2>\n",
        )

    def test_setext_heading(self) -> None:
        self.assert_html(
            "Title\n=====\n",
            "<h1>\n\tTitle\n</h1>\n",
        )

    def test_inline_formatting_stays_on_one_line(self) -> None:
        self.assert_html(
            "A **b** *i* ~~d~~ ==m==.\n",
            "<p>\n"
            "\tA <strong>b</strong> <em>i</em> "
            "<del>d</del> <mark>m</mark>.\n"
            "</p>\n",
        )
        self.assert_html(
            "B ++x++ --s-- ~u~ ^p^.\n",
            "<p>\n"
            "\tB <ins>x</ins> <small>s</small> "
            "<sub>u</sub> <sup>p</sup>.\n"
            "</p>\n",
        )

    def test_raw_inline_html(self) -> None:
        self.assert_html(
            "A <b>bold</b> and <i>italic</i> and <small>small</small>.\n",
            "<p>\n"
            "\tA <b>bold</b> and <i>italic</i> and <small>small</small>.\n"
            "</p>\n",
        )

    def test_unordered_list(self) -> None:
        self.assert_html(
            "- one\n- two\n",
            "<ul>\n"
            "\t<li>\n"
            "\t\tone\n"
            "\t</li>\n"
            "\t<li>\n"
            "\t\ttwo\n"
            "\t</li>\n"
            "</ul>\n",
        )

    def test_ordered_list(self) -> None:
        self.assert_html(
            "1. one\n2. two\n",
            "<ol>\n"
            "\t<li>\n"
            "\t\tone\n"
            "\t</li>\n"
            "\t<li>\n"
            "\t\ttwo\n"
            "\t</li>\n"
            "</ol>\n",
        )

    def test_nested_list(self) -> None:
        self.assert_html(
            "- parent\n  - child\n",
            "<ul>\n"
            "\t<li>\n"
            "\t\tparent\n"
            "\t\t<ul>\n"
            "\t\t\t<li>\n"
            "\t\t\t\tchild\n"
            "\t\t\t</li>\n"
            "\t\t</ul>\n"
            "\t</li>\n"
            "</ul>\n",
        )

    def test_read_only_task_list(self) -> None:
        self.assert_html(
            "- [ ] todo\n- [x] done\n",
            "<ul>\n"
            "\t<li>\n"
            "\t\t<input type=\"checkbox\" disabled>\n"
            "\t\ttodo\n"
            "\t</li>\n"
            "\t<li>\n"
            "\t\t<input type=\"checkbox\" checked disabled>\n"
            "\t\tdone\n"
            "\t</li>\n"
            "</ul>\n",
        )

    def test_table(self) -> None:
        self.assert_html(
            "| Name | Value |\n| --- | --- |\n| A | 1 |\n",
            "<table>\n"
            "\t<thead>\n"
            "\t\t<tr>\n"
            "\t\t\t<th>\n"
            "\t\t\t\tName\n"
            "\t\t\t</th>\n"
            "\t\t\t<th>\n"
            "\t\t\t\tValue\n"
            "\t\t\t</th>\n"
            "\t\t</tr>\n"
            "\t</thead>\n"
            "\t<tbody>\n"
            "\t\t<tr>\n"
            "\t\t\t<td>\n"
            "\t\t\t\tA\n"
            "\t\t\t</td>\n"
            "\t\t\t<td>\n"
            "\t\t\t\t1\n"
            "\t\t\t</td>\n"
            "\t\t</tr>\n"
            "\t</tbody>\n"
            "</table>\n",
        )

    def test_blockquote(self) -> None:
        self.assert_html(
            "> quoted\n",
            "<blockquote>\n"
            "\t<p>\n"
            "\t\tquoted\n"
            "\t</p>\n"
            "</blockquote>\n",
        )

    def test_fenced_code_block(self) -> None:
        self.assert_html(
            "```\nx = 1\n```\n",
            "<pre>\n"
            "\t<code>\n"
            "\t\tx = 1\n"
            "\t</code>\n"
            "</pre>\n",
        )

    def test_horizontal_rule(self) -> None:
        self.assert_html("---\n", "<hr>\n")

    def test_html_is_escaped(self) -> None:
        self.assert_html(
            "1 < 2 & 3 > 2\n",
            "<p>\n\t1 &lt; 2 &amp; 3 &gt; 2\n</p>\n",
        )

    def test_rows_are_wrapped_at_80_characters(self) -> None:
        markdown = (
            "This is a very long line that should definitely be wrapped "
            "because it is well over the eighty character limit and needs "
            "to break at spaces.\n"
        )
        expected = (
            "<p>\n"
            "\tThis is a very long line that should definitely be wrapped "
            "because it is well\n"
            "\tover the eighty character limit and needs to break at spaces.\n"
            "</p>\n"
        )
        self.assert_html(markdown, expected)

        for line in convert(markdown).splitlines():
            self.assertLessEqual(len(line), 80)


    def test_hard_line_break(self) -> None:
        self.assert_html(
            "line one  \nline two\n",
            "<p>\n"
            "\tline one\n"
            "\t<br>\n"
            "\tline two\n"
            "</p>\n",
        )

    def test_table_alignment(self) -> None:
        self.assert_html(
            "| L | C | R |\n| :-- | :-: | --: |\n| 1 | 2 | 3 |\n",
            "<table>\n"
            "\t<thead>\n"
            "\t\t<tr>\n"
            '\t\t\t<th align="left">\n'
            "\t\t\t\tL\n"
            "\t\t\t</th>\n"
            '\t\t\t<th align="center">\n'
            "\t\t\t\tC\n"
            "\t\t\t</th>\n"
            '\t\t\t<th align="right">\n'
            "\t\t\t\tR\n"
            "\t\t\t</th>\n"
            "\t\t</tr>\n"
            "\t</thead>\n"
            "\t<tbody>\n"
            "\t\t<tr>\n"
            '\t\t\t<td align="left">\n'
            "\t\t\t\t1\n"
            "\t\t\t</td>\n"
            '\t\t\t<td align="center">\n'
            "\t\t\t\t2\n"
            "\t\t\t</td>\n"
            '\t\t\t<td align="right">\n'
            "\t\t\t\t3\n"
            "\t\t\t</td>\n"
            "\t\t</tr>\n"
            "\t</tbody>\n"
            "</table>\n",
        )

    def test_indented_code_block(self) -> None:
        self.assert_html(
            "    x = 1\n    y = 2\n",
            "<pre>\n"
            "\t<code>\n"
            "\t\tx = 1\n"
            "\t\ty = 2\n"
            "\t</code>\n"
            "</pre>\n",
        )

    def test_caret_and_tilde_extensions(self) -> None:
        self.assert_html(
            "^^ins^^ ^sup^ ~~del~~ ~sub~\n",
            "<p>\n"
            "\t<ins>ins</ins> <sup>sup</sup> "
            "<del>del</del> <sub>sub</sub>\n"
            "</p>\n",
        )

    def test_script_tag_is_escaped(self) -> None:
        self.assert_html(
            '<script>alert("x")</script>\n',
            "<p>\n"
            '\t&lt;script&gt;alert("x")&lt;/script&gt;\n'
            "</p>\n",
        )

    def test_link_is_on_its_own_lines(self) -> None:
        self.assert_html(
            "[Example](https://example.com)\n",
            "<p>\n"
            '\t<a href="https://example.com">\n'
            "\t\tExample\n"
            "\t</a>\n"
            "</p>\n",
        )


if __name__ == "__main__":
    unittest.main()
