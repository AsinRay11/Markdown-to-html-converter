#!/usr/bin/env python3
"""Blackbox tests for markdown_to_html.py.

The converter is executed as a separate process: Markdown is written to its
stdin and the resulting HTML is compared against the expected stdout.
"""

import os
import subprocess
import sys
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "markdown_to_html.py")


def run_converter(markdown):
    """Run the converter as a black box and return (stdout, stderr, code)."""
    process = subprocess.run(
        [sys.executable, SCRIPT],
        input=markdown,
        text=True,
        capture_output=True,
    )
    return process.stdout, process.stderr, process.returncode


class ConverterTestCase(unittest.TestCase):
    def convert(self, markdown):
        stdout, stderr, code = run_converter(markdown)
        self.assertEqual(code, 0, msg="converter failed: %s" % stderr)
        return stdout

    def assert_html(self, markdown, expected):
        self.assertEqual(self.convert(markdown), expected)


class TestHeadings(ConverterTestCase):
    def test_level_one(self):
        self.assert_html("# Hello\n", "<h1>\n\tHello\n</h1>\n")

    def test_all_levels(self):
        expected = "".join(
            "<h%d>\n\tTitle\n</h%d>\n" % (level, level)
            for level in range(1, 7)
        )
        markdown = "".join("#" * level + " Title\n" for level in range(1, 7))
        self.assert_html(markdown, expected)

    def test_inline_markup_in_heading(self):
        self.assert_html(
            "# A **bold** title\n",
            "<h1>\n\tA <strong>bold</strong> title\n</h1>\n",
        )


class TestParagraphs(ConverterTestCase):
    def test_simple_paragraph(self):
        self.assert_html("Hello world\n", "<p>\n\tHello world\n</p>\n")

    def test_two_paragraphs(self):
        self.assert_html(
            "First\n\nSecond\n",
            "<p>\n\tFirst\n</p>\n<p>\n\tSecond\n</p>\n",
        )

    def test_soft_line_break_is_joined(self):
        self.assert_html(
            "one\ntwo\nthree\n",
            "<p>\n\tone two three\n</p>\n",
        )

    def test_empty_input(self):
        self.assert_html("", "")


class TestInlineFormatting(ConverterTestCase):
    def test_bold_and_italic_stay_on_one_line(self):
        self.assert_html(
            "This is **bold** and *italic* text.\n",
            "<p>\n\tThis is <strong>bold</strong> and <em>italic</em> text.\n</p>\n",
        )

    def test_underscore_variants(self):
        self.assert_html(
            "A __strong__ and _emphasised_ word.\n",
            "<p>\n\tA <strong>strong</strong> and <em>emphasised</em> word.\n</p>\n",
        )

    def test_other_inline_elements(self):
        self.assert_html(
            "==marked== ~~gone~~ ++added++ ^up^ ~down~ `code`\n",
            "<p>\n"
            "\t<mark>marked</mark> <del>gone</del> <ins>added</ins> "
            "<sup>up</sup> <sub>down</sub> <code>code</code>\n"
            "</p>\n",
        )

    def test_nested_inline_markup(self):
        self.assert_html(
            "**bold with *italic* inside**\n",
            "<p>\n\t<strong>bold with <em>italic</em> inside</strong>\n</p>\n",
        )

    def test_link(self):
        self.assert_html(
            "See [the site](https://example.com).\n",
            '<p>\n\tSee <a href="https://example.com">the site</a>.\n</p>\n',
        )

    def test_raw_inline_tags_stay_on_the_same_line(self):
        self.assert_html(
            "<b>bold</b> <i>italic</i> <small>small</small>\n",
            "<p>\n\t<b>bold</b> <i>italic</i> <small>small</small>\n</p>\n",
        )


class TestLists(ConverterTestCase):
    def test_unordered_list(self):
        self.assert_html(
            "- one\n- two\n",
            "<ul>\n\t<li>\n\t\tone\n\t</li>\n\t<li>\n\t\ttwo\n\t</li>\n</ul>\n",
        )

    def test_ordered_list(self):
        self.assert_html(
            "1. one\n2. two\n",
            "<ol>\n\t<li>\n\t\tone\n\t</li>\n\t<li>\n\t\ttwo\n\t</li>\n</ol>\n",
        )

    def test_nested_list(self):
        expected = (
            "<ul>\n"
            "\t<li>\n"
            "\t\touter\n"
            "\t\t<ul>\n"
            "\t\t\t<li>\n"
            "\t\t\t\tinner\n"
            "\t\t\t</li>\n"
            "\t\t</ul>\n"
            "\t</li>\n"
            "</ul>\n"
        )
        self.assert_html("- outer\n  - inner\n", expected)

    def test_inline_markup_in_list_item(self):
        self.assert_html(
            "- a **bold** item\n",
            "<ul>\n\t<li>\n\t\ta <strong>bold</strong> item\n\t</li>\n</ul>\n",
        )


class TestTaskLists(ConverterTestCase):
    def test_unchecked_and_checked(self):
        expected = (
            "<ul>\n"
            "\t<li>\n"
            '\t\t<input type="checkbox" disabled>\n'
            "\t\ttodo\n"
            "\t</li>\n"
            "\t<li>\n"
            '\t\t<input type="checkbox" checked disabled>\n'
            "\t\tdone\n"
            "\t</li>\n"
            "</ul>\n"
        )
        self.assert_html("- [ ] todo\n- [x] done\n", expected)

    def test_uppercase_x_is_checked(self):
        self.assert_html(
            "- [X] done\n",
            '<ul>\n\t<li>\n\t\t<input type="checkbox" checked disabled>\n'
            "\t\tdone\n\t</li>\n</ul>\n",
        )


class TestTables(ConverterTestCase):
    def test_simple_table(self):
        expected = (
            "<table>\n"
            "\t<thead>\n"
            "\t\t<tr>\n"
            "\t\t\t<th>\n"
            "\t\t\t\tName\n"
            "\t\t\t</th>\n"
            "\t\t\t<th>\n"
            "\t\t\t\tAge\n"
            "\t\t\t</th>\n"
            "\t\t</tr>\n"
            "\t</thead>\n"
            "\t<tbody>\n"
            "\t\t<tr>\n"
            "\t\t\t<td>\n"
            "\t\t\t\tAlice\n"
            "\t\t\t</td>\n"
            "\t\t\t<td>\n"
            "\t\t\t\t30\n"
            "\t\t\t</td>\n"
            "\t\t</tr>\n"
            "\t\t<tr>\n"
            "\t\t\t<td>\n"
            "\t\t\t\tBob\n"
            "\t\t\t</td>\n"
            "\t\t\t<td>\n"
            "\t\t\t\t25\n"
            "\t\t\t</td>\n"
            "\t\t</tr>\n"
            "\t</tbody>\n"
            "</table>\n"
        )
        markdown = "| Name | Age |\n| --- | --- |\n| Alice | 30 |\n| Bob | 25 |\n"
        self.assert_html(markdown, expected)

    def test_alignment_markers_are_accepted(self):
        expected = (
            "<table>\n"
            "\t<thead>\n"
            "\t\t<tr>\n"
            "\t\t\t<th>\n"
            "\t\t\t\tLeft\n"
            "\t\t\t</th>\n"
            "\t\t\t<th>\n"
            "\t\t\t\tRight\n"
            "\t\t\t</th>\n"
            "\t\t</tr>\n"
            "\t</thead>\n"
            "\t<tbody>\n"
            "\t\t<tr>\n"
            "\t\t\t<td>\n"
            "\t\t\t\ta\n"
            "\t\t\t</td>\n"
            "\t\t\t<td>\n"
            "\t\t\t\tb\n"
            "\t\t\t</td>\n"
            "\t\t</tr>\n"
            "\t</tbody>\n"
            "</table>\n"
        )
        markdown = "| Left | Right |\n| :--- | ---: |\n| a | b |\n"
        self.assert_html(markdown, expected)

    def test_inline_markup_in_table(self):
        self.assert_html(
            "| A |\n| --- |\n| **bold** |\n",
            "<table>\n\t<thead>\n\t\t<tr>\n\t\t\t<th>\n\t\t\t\tA\n"
            "\t\t\t</th>\n\t\t</tr>\n\t</thead>\n\t<tbody>\n\t\t<tr>\n"
            "\t\t\t<td>\n\t\t\t\t<strong>bold</strong>\n\t\t\t</td>\n"
            "\t\t</tr>\n\t</tbody>\n</table>\n",
        )


class TestCodeBlocks(ConverterTestCase):
    def test_fenced_code_block(self):
        self.assert_html(
            "```python\nprint('hi')\n```\n",
            "<pre>\n\t<code>\n\t\tprint('hi')\n\t</code>\n</pre>\n",
        )

    def test_code_is_escaped(self):
        self.assert_html(
            "```\nif a < b && c > d:\n```\n",
            "<pre>\n\t<code>\n\t\tif a &lt; b &amp;&amp; c &gt; d:\n"
            "\t</code>\n</pre>\n",
        )

    def test_multiple_code_lines(self):
        self.assert_html(
            "```\na\nb\n```\n",
            "<pre>\n\t<code>\n\t\ta\n\t\tb\n\t</code>\n</pre>\n",
        )


class TestOtherBlocks(ConverterTestCase):
    def test_blockquote(self):
        self.assert_html(
            "> quoted\n",
            "<blockquote>\n\t<p>\n\t\tquoted\n\t</p>\n</blockquote>\n",
        )

    def test_horizontal_rule(self):
        self.assert_html("---\n", "<hr>\n")

    def test_mixed_document(self):
        markdown = "# Title\n\nText with **bold**.\n\n- [x] done\n"
        expected = (
            "<h1>\n\tTitle\n</h1>\n"
            "<p>\n\tText with <strong>bold</strong>.\n</p>\n"
            "<ul>\n\t<li>\n\t\t<input type=\"checkbox\" checked disabled>\n"
            "\t\tdone\n\t</li>\n</ul>\n"
        )
        self.assert_html(markdown, expected)


class TestLineWrapping(ConverterTestCase):
    def test_long_line_is_wrapped_at_a_space(self):
        markdown = "word " * 20  # 20 words, 99 characters once stripped
        expected = (
            "<p>\n"
            "\t" + " ".join(["word"] * 16) + "\n"
            "\t" + " ".join(["word"] * 4) + "\n"
            "</p>\n"
        )
        self.assert_html(markdown, expected)

    def test_no_line_is_longer_than_eighty_characters(self):
        markdown = "lorem ipsum dolor sit amet " * 8 + "\n"
        output = self.convert(markdown)
        for line in output.splitlines():
            if line.startswith("\t") and "<" not in line:
                self.assertLessEqual(len(line.lstrip("\t")), 80, msg=line)

    def test_break_is_a_plain_newline_not_br(self):
        markdown = "word " * 20
        output = self.convert(markdown)
        self.assertNotIn("<br>", output)
        self.assertNotIn("<br/>", output)

    def test_inline_tags_do_not_count_towards_the_limit(self):
        # 75 visible characters but far more than 80 raw characters because
        # of the <strong> tags, so it must stay on a single line.
        markdown = "**" + ("a" * 70) + "** tail\n"
        output = self.convert(markdown)
        self.assertEqual(
            output,
            "<p>\n\t<strong>%s</strong> tail\n</p>\n" % ("a" * 70),
        )

    def test_wrapping_keeps_inline_tags_intact(self):
        markdown = (
            "alpha beta **gamma delta** epsilon zeta eta theta iota kappa "
            "lambda mu nu xi omicron\n"
        )
        output = self.convert(markdown)
        self.assertIn("<strong>gamma delta</strong>", output)
        # The inline tag must not be split across a line break.
        self.assertEqual(output.count("<strong>"), 1)
        self.assertEqual(output.count("</strong>"), 1)


if __name__ == "__main__":
    unittest.main()
