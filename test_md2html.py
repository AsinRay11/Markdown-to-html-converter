#!/usr/bin/env python3
"""Blackbox tests for md2html.py.

The converter is executed as a separate process: Markdown is written to its
standard input and the complete HTML written to standard output is compared
with the expected value.
"""

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PROGRAM = os.path.join(HERE, "md2html.py")


def convert(markdown):
    """Run the converter as a black box and return its stdout."""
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


class ConverterTestCase(unittest.TestCase):
    def assert_html(self, markdown, expected):
        self.assertEqual(convert(markdown), expected)


class TestBasics(ConverterTestCase):
    def test_empty_input(self):
        self.assert_html("", "")

    def test_paragraph(self):
        self.assert_html(
            "Hello world\n",
            "<p>\n\tHello world\n</p>\n",
        )

    def test_multiple_paragraphs(self):
        self.assert_html(
            "One\n\nTwo\n",
            "<p>\n\tOne\n</p>\n<p>\n\tTwo\n</p>\n",
        )

    def test_soft_line_breaks_are_joined(self):
        self.assert_html(
            "one\ntwo\nthree\n",
            "<p>\n\tone two three\n</p>\n",
        )

    def test_html_special_characters_are_escaped(self):
        self.assert_html(
            "1 < 2 & 3 > 2\n",
            "<p>\n\t1 &lt; 2 &amp; 3 &gt; 2\n</p>\n",
        )

    def test_script_tags_are_escaped(self):
        self.assert_html(
            '<script>alert("x")</script>\n',
            "<p>\n"
            '\t&lt;script&gt;alert("x")&lt;/script&gt;\n'
            "</p>\n",
        )


class TestHeadings(ConverterTestCase):
    def test_atx_heading(self):
        self.assert_html(
            "## Title\n",
            "<h2>\n\tTitle\n</h2>\n",
        )

    def test_all_heading_levels(self):
        expected = "".join(
            "<h%d>\n\tTitle\n</h%d>\n" % (level, level)
            for level in range(1, 7)
        )
        markdown = "".join("#" * level + " Title\n" for level in range(1, 7))
        self.assert_html(markdown, expected)

    def test_setext_heading(self):
        self.assert_html(
            "Title\n=====\n",
            "<h1>\n\tTitle\n</h1>\n",
        )

    def test_inline_markup_in_heading(self):
        self.assert_html(
            "# A **bold** title\n",
            "<h1>\n\tA <strong>bold</strong> title\n</h1>\n",
        )


class TestInlineFormatting(ConverterTestCase):
    def test_inline_elements_stay_on_one_line(self):
        self.assert_html(
            "A **b** *i* ~~d~~ ==m== ++u++ --s-- ~sub~ ^sup^ `code`.\n",
            "<p>\n"
            "\tA <strong>b</strong> <em>i</em> <del>d</del> "
            "<mark>m</mark> <ins>u</ins> <small>s</small> "
            "<sub>sub</sub> <sup>sup</sup> <code>code</code>.\n"
            "</p>\n",
        )

    def test_bold_italic_combination(self):
        self.assert_html(
            "***both***\n",
            "<p>\n\t<strong><em>both</em></strong>\n</p>\n",
        )

    def test_link_stays_on_the_same_line(self):
        self.assert_html(
            "See [the site](https://example.com).\n",
            "<p>\n"
            '\tSee <a href="https://example.com">the site</a>.\n'
            "</p>\n",
        )

    def test_raw_inline_tags_stay_on_the_same_line(self):
        self.assert_html(
            "A <b>bold</b> and <i>italic</i> word.\n",
            "<p>\n\tA <b>bold</b> and <i>italic</i> word.\n</p>\n",
        )

    def test_nested_inline_markup(self):
        self.assert_html(
            "**bold with *italic* inside**\n",
            "<p>\n\t<strong>bold with <em>italic</em> inside</strong>\n</p>\n",
        )

    def test_hard_line_break(self):
        self.assert_html(
            "line one  \nline two\n",
            "<p>\n\tline one\n\t<br>\n\tline two\n</p>\n",
        )


class TestLists(ConverterTestCase):
    def test_unordered_list(self):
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

    def test_ordered_list(self):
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

    def test_nested_list(self):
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

    def test_inline_markup_in_list_item(self):
        self.assert_html(
            "- a **bold** item\n",
            "<ul>\n"
            "\t<li>\n"
            "\t\ta <strong>bold</strong> item\n"
            "\t</li>\n"
            "</ul>\n",
        )


class TestTaskLists(ConverterTestCase):
    def test_read_only_checkboxes(self):
        self.assert_html(
            "- [ ] todo\n- [x] done\n- [X] also done\n",
            "<ul>\n"
            "\t<li>\n"
            '\t\t<input type="checkbox" disabled>\n'
            "\t\ttodo\n"
            "\t</li>\n"
            "\t<li>\n"
            '\t\t<input type="checkbox" checked disabled>\n'
            "\t\tdone\n"
            "\t</li>\n"
            "\t<li>\n"
            '\t\t<input type="checkbox" checked disabled>\n'
            "\t\talso done\n"
            "\t</li>\n"
            "</ul>\n",
        )


class TestTables(ConverterTestCase):
    def test_table_cells_are_centered(self):
        self.assert_html(
            "| Name | Value |\n| --- | --- |\n| A | 1 |\n",
            "<table>\n"
            "\t<thead>\n"
            "\t\t<tr>\n"
            '\t\t\t<th align="center">\n'
            "\t\t\t\tName\n"
            "\t\t\t</th>\n"
            '\t\t\t<th align="center">\n'
            "\t\t\t\tValue\n"
            "\t\t\t</th>\n"
            "\t\t</tr>\n"
            "\t</thead>\n"
            "\t<tbody>\n"
            "\t\t<tr>\n"
            '\t\t\t<td align="center">\n'
            "\t\t\t\tA\n"
            "\t\t\t</td>\n"
            '\t\t\t<td align="center">\n'
            "\t\t\t\t1\n"
            "\t\t\t</td>\n"
            "\t\t</tr>\n"
            "\t</tbody>\n"
            "</table>\n",
        )

    def test_alignment_markers_are_still_centered(self):
        # AGENT.md requires every th and td to be centered, regardless of the
        # alignment markers used in the Markdown table separator.
        output = convert(
            "| L | C | R |\n| :-- | :-: | --: |\n| 1 | 2 | 3 |\n"
        )
        self.assertIn('<th align="center">', output)
        self.assertIn('<td align="center">', output)
        self.assertNotIn('align="left"', output)
        self.assertNotIn('align="right"', output)

    def test_inline_markup_in_table(self):
        self.assert_html(
            "| A |\n| --- |\n| **bold** |\n",
            "<table>\n"
            "\t<thead>\n"
            "\t\t<tr>\n"
            '\t\t\t<th align="center">\n'
            "\t\t\t\tA\n"
            "\t\t\t</th>\n"
            "\t\t</tr>\n"
            "\t</thead>\n"
            "\t<tbody>\n"
            "\t\t<tr>\n"
            '\t\t\t<td align="center">\n'
            "\t\t\t\t<strong>bold</strong>\n"
            "\t\t\t</td>\n"
            "\t\t</tr>\n"
            "\t</tbody>\n"
            "</table>\n",
        )


class TestCodeBlocks(ConverterTestCase):
    def test_fenced_code_block(self):
        self.assert_html(
            "```\nx = 1\n```\n",
            "<pre>\n"
            "\t<code>\n"
            "\t\tx = 1\n"
            "\t</code>\n"
            "</pre>\n",
        )

    def test_code_is_escaped(self):
        self.assert_html(
            "```\nif a < b && c > d:\n```\n",
            "<pre>\n"
            "\t<code>\n"
            "\t\tif a &lt; b &amp;&amp; c &gt; d:\n"
            "\t</code>\n"
            "</pre>\n",
        )

    def test_indented_code_block(self):
        self.assert_html(
            "    x = 1\n    y = 2\n",
            "<pre>\n"
            "\t<code>\n"
            "\t\tx = 1\n"
            "\t\ty = 2\n"
            "\t</code>\n"
            "</pre>\n",
        )


class TestOtherBlocks(ConverterTestCase):
    def test_blockquote(self):
        self.assert_html(
            "> quoted\n",
            "<blockquote>\n"
            "\t<p>\n"
            "\t\tquoted\n"
            "\t</p>\n"
            "</blockquote>\n",
        )

    def test_horizontal_rule(self):
        self.assert_html("---\n", "<hr>\n")


class TestFootnotes(ConverterTestCase):
    def test_reference_and_definition(self):
        self.assert_html(
            "Text[^note].\n\n[^note]: A footnote.\n",
            "<p>\n"
            '\tText<sup><a href="#note">1</a></sup>.\n'
            "</p>\n"
            '<p id="note">\n'
            "\t[1] A footnote.\n"
            "</p>\n",
        )

    def test_numbers_follow_reference_order(self):
        self.assert_html(
            "A[^second] B[^first].\n\n"
            "[^first]: First note.\n"
            "[^second]: Second note.\n",
            "<p>\n"
            '\tA<sup><a href="#second">1</a></sup> '
            'B<sup><a href="#first">2</a></sup>.\n'
            "</p>\n"
            '<p id="second">\n'
            "\t[1] Second note.\n"
            "</p>\n"
            '<p id="first">\n'
            "\t[2] First note.\n"
            "</p>\n",
        )

    def test_footnote_content_supports_inline_markup(self):
        self.assert_html(
            "Ref[^x].\n\n[^x]: Has **bold** text.\n",
            "<p>\n"
            '\tRef<sup><a href="#x">1</a></sup>.\n'
            "</p>\n"
            '<p id="x">\n'
            "\t[1] Has <strong>bold</strong> text.\n"
            "</p>\n",
        )

    def test_footnote_reference_inside_list_item(self):
        self.assert_html(
            "- item[^x]\n\n[^x]: A note.\n",
            "<ul>\n"
            "\t<li>\n"
            '\t\titem<sup><a href="#x">1</a></sup>\n'
            "\t</li>\n"
            "</ul>\n"
            '<p id="x">\n'
            "\t[1] A note.\n"
            "</p>\n",
        )


class TestLineWrapping(ConverterTestCase):
    def test_eighty_visible_characters_do_not_wrap(self):
        # Eight ten-character words contain exactly 80 non-whitespace chars.
        markdown = " ".join(["abcdefghij"] * 8) + "\n"
        expected = "<p>\n\t" + " ".join(["abcdefghij"] * 8) + "\n</p>\n"
        self.assert_html(markdown, expected)

    def test_more_than_eighty_visible_characters_wrap(self):
        # Nine words contain 90 visible characters, so the ninth word is put
        # on a new line.  Whitespace is not counted towards the limit.
        markdown = " ".join(["abcdefghij"] * 9) + "\n"
        expected = (
            "<p>\n"
            "\t" + " ".join(["abcdefghij"] * 8) + "\n"
            "\t" + "abcdefghij" + "\n"
            "</p>\n"
        )
        self.assert_html(markdown, expected)

    def test_wrap_uses_a_plain_newline_not_a_br(self):
        output = convert("word " * 30)
        self.assertNotIn("<br>", output)
        self.assertNotIn("<br/>", output)
        self.assertNotIn("<br />", output)
        self.assertGreater(len(output.splitlines()), 3)

    def test_inline_tags_do_not_count_towards_the_limit(self):
        # 75 visible text characters plus a short tail: must stay on one line.
        markdown = "**" + ("a" * 70) + "** tail\n"
        expected = (
            "<p>\n\t<strong>%s</strong> tail\n</p>\n" % ("a" * 70)
        )
        self.assert_html(markdown, expected)

    def test_wrapping_does_not_split_an_inline_element(self):
        markdown = (
            "alpha beta **gamma delta** epsilon zeta eta theta iota kappa "
            "lambda mu nu xi omicron\n"
        )
        output = convert(markdown)
        self.assertIn("<strong>gamma delta</strong>", output)


if __name__ == "__main__":
    unittest.main()
