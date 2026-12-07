#!/usr/bin/env python3
"""Black-box tests for md2html.py.

Every test runs the converter as a separate process, writes Markdown to its
stdin and compares the complete stdout with the expected HTML fragment.
"""

import os
import subprocess
import sys
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "md2html.py")


class Md2HtmlTests(unittest.TestCase):
    def convert(self, markdown):
        process = subprocess.run(
            [sys.executable, SCRIPT],
            input=markdown,
            text=True,
            capture_output=True,
        )
        self.assertEqual(
            process.returncode,
            0,
            msg="md2html.py exited with an error:\n" + process.stderr,
        )
        return process.stdout

    def assert_html(self, markdown, expected):
        self.assertEqual(self.convert(markdown), expected)

    # -- headings and paragraphs -------------------------------------------

    def test_heading_and_paragraph(self):
        self.assert_html(
            "# Title\n\nHello world\n",
            "<h1>\n"
            "\tTitle\n"
            "</h1>\n"
            "<p>\n"
            "\tHello world\n"
            "</p>\n",
        )

    def test_all_heading_levels(self):
        markdown = "\n".join(
            ["# h1", "## h2", "### h3", "#### h4", "##### h5", "###### h6"]
        ) + "\n"
        expected = "".join(
            "<h{0}>\n\th{0}\n</h{0}>\n".format(level)
            for level in range(1, 7)
        )
        self.assert_html(markdown, expected)

    def test_setext_headings(self):
        self.assert_html(
            "Title\n=====\n\nSubtitle\n--------\n",
            "<h1>\n"
            "\tTitle\n"
            "</h1>\n"
            "<h2>\n"
            "\tSubtitle\n"
            "</h2>\n",
        )

    def test_heading_inline_markup_and_closing_hashes(self):
        self.assert_html(
            "## A **bold** title ##\n",
            "<h2>\n"
            "\tA <strong>bold</strong> title\n"
            "</h2>\n",
        )

    def test_paragraph_lines_are_joined(self):
        self.assert_html(
            "first line\nsecond line\n",
            "<p>\n"
            "\tfirst line second line\n"
            "</p>\n",
        )

    def test_multiple_paragraphs(self):
        self.assert_html(
            "one\n\ntwo\n",
            "<p>\n"
            "\tone\n"
            "</p>\n"
            "<p>\n"
            "\ttwo\n"
            "</p>\n",
        )

    def test_empty_input_produces_no_output(self):
        self.assert_html("", "")
        self.assert_html("\n\n\n", "")

    def test_crlf_input(self):
        self.assert_html(
            "# Title\r\n\r\nText\r\n",
            "<h1>\n"
            "\tTitle\n"
            "</h1>\n"
            "<p>\n"
            "\tText\n"
            "</p>\n",
        )

    # -- other blocks -------------------------------------------------------

    def test_horizontal_rule(self):
        self.assert_html("---\n", "<hr>\n")

    def test_blockquote(self):
        self.assert_html(
            "> quoted text\n> more text\n",
            "<blockquote>\n"
            "\t<p>\n"
            "\t\tquoted text more text\n"
            "\t</p>\n"
            "</blockquote>\n",
        )

    def test_nested_blockquote(self):
        self.assert_html(
            "> outer\n> > inner\n",
            "<blockquote>\n"
            "\t<p>\n"
            "\t\touter\n"
            "\t</p>\n"
            "\t<blockquote>\n"
            "\t\t<p>\n"
            "\t\t\tinner\n"
            "\t\t</p>\n"
            "\t</blockquote>\n"
            "</blockquote>\n",
        )

    def test_fenced_code_block(self):
        self.assert_html(
            "```\nline1\nline2 <tag>\n```\n",
            "<pre>\n"
            "\tline1\n"
            "\tline2 &lt;tag&gt;\n"
            "</pre>\n",
        )

    def test_footnote_like_text_in_code_block_is_not_a_definition(self):
        self.assert_html(
            "```\n[^x]: not a definition\n```\n",
            "<pre>\n"
            "\t[^x]: not a definition\n"
            "</pre>\n",
        )

    def test_hard_line_break_gets_its_own_line(self):
        self.assert_html(
            "line one  \nline two\n",
            "<p>\n"
            "\tline one\n"
            "\t<br>\n"
            "\tline two\n"
            "</p>\n",
        )

    # -- inline formatting --------------------------------------------------

    def test_inline_elements_stay_on_one_line(self):
        self.assert_html(
            "**bold** __strong__ *em* _em_ `code` "
            "[link](http://example.com) ~~del~~ ==mark== ++ins++ "
            "H~2~O x^2^ <small>small</small>\n",
            "<p>\n"
            "\t<strong>bold</strong> <strong>strong</strong> "
            "<em>em</em> <em>em</em> <code>code</code> "
            '<a href="http://example.com">link</a> '
            "<del>del</del> <mark>mark</mark> <ins>ins</ins> "
            "H<sub>2</sub>O x<sup>2</sup> <small>small</small>\n"
            "</p>\n",
        )

    def test_nested_emphasis(self):
        self.assert_html(
            "**bold with *italic* inside**\n",
            "<p>\n"
            "\t<strong>bold with <em>italic</em> inside</strong>\n"
            "</p>\n",
        )

    def test_intraword_underscores_are_literal(self):
        self.assert_html(
            "foo_bar_baz and foo__bar__baz\n",
            "<p>\n"
            "\tfoo_bar_baz and foo__bar__baz\n"
            "</p>\n",
        )

    def test_inline_code_is_escaped_and_not_formatted(self):
        self.assert_html(
            "`a < b & *not emphasis*`\n",
            "<p>\n"
            "\t<code>a &lt; b &amp; *not emphasis*</code>\n"
            "</p>\n",
        )

    def test_autolink(self):
        self.assert_html(
            "<https://example.com>\n",
            "<p>\n"
            '\t<a href="https://example.com">https://example.com</a>\n'
            "</p>\n",
        )

    def test_link_with_title(self):
        self.assert_html(
            '[site](https://example.com "Example")\n',
            "<p>\n"
            '\t<a href="https://example.com" title="Example">site</a>\n'
            "</p>\n",
        )

    def test_image_is_not_inline(self):
        self.assert_html(
            "before ![alt text](picture.png) after\n",
            "<p>\n"
            "\tbefore\n"
            '\t<img src="picture.png" alt="alt text">\n'
            "\tafter\n"
            "</p>\n",
        )

    def test_html_special_characters_are_escaped(self):
        self.assert_html(
            "5 < 6 & 7 > 3 <script>alert(1)</script>\n",
            "<p>\n"
            "\t5 &lt; 6 &amp; 7 &gt; 3 "
            "&lt;script&gt;alert(1)&lt;/script&gt;\n"
            "</p>\n",
        )

    def test_raw_inline_tags_stay_on_the_same_line(self):
        self.assert_html(
            "A <b>bold</b> and <i>italic</i> and <small>small</small>.\n",
            "<p>\n"
            "\tA <b>bold</b> and <i>italic</i> and <small>small</small>.\n"
            "</p>\n",
        )

    # -- lists and checkboxes ----------------------------------------------

    def test_unordered_list_with_nesting(self):
        self.assert_html(
            "- one\n- two\n  - nested\n",
            "<ul>\n"
            "\t<li>\n"
            "\t\tone\n"
            "\t</li>\n"
            "\t<li>\n"
            "\t\ttwo\n"
            "\t\t<ul>\n"
            "\t\t\t<li>\n"
            "\t\t\t\tnested\n"
            "\t\t\t</li>\n"
            "\t\t</ul>\n"
            "\t</li>\n"
            "</ul>\n",
        )

    def test_ordered_list_with_nesting(self):
        self.assert_html(
            "1. first\n2. second\n   1. inner\n",
            "<ol>\n"
            "\t<li>\n"
            "\t\tfirst\n"
            "\t</li>\n"
            "\t<li>\n"
            "\t\tsecond\n"
            "\t\t<ol>\n"
            "\t\t\t<li>\n"
            "\t\t\t\tinner\n"
            "\t\t\t</li>\n"
            "\t\t</ol>\n"
            "\t</li>\n"
            "</ol>\n",
        )

    def test_ordered_list_start_number_is_preserved(self):
        self.assert_html(
            "3. three\n4. four\n",
            '<ol start="3">\n'
            "\t<li>\n"
            "\t\tthree\n"
            "\t</li>\n"
            "\t<li>\n"
            "\t\tfour\n"
            "\t</li>\n"
            "</ol>\n",
        )

    def test_read_only_checkboxes(self):
        self.assert_html(
            "- [ ] todo\n- [x] done\n- [X] also done\n",
            "<ul>\n"
            "\t<li>\n"
            '\t\t<input type="checkbox" disabled>\n'
            "\t\ttodo\n"
            "\t</li>\n"
            "\t<li>\n"
            '\t\t<input type="checkbox" disabled checked>\n'
            "\t\tdone\n"
            "\t</li>\n"
            "\t<li>\n"
            '\t\t<input type="checkbox" disabled checked>\n'
            "\t\talso done\n"
            "\t</li>\n"
            "</ul>\n",
        )

    def test_checkbox_attribute_order(self):
        output = self.convert("- [ ] todo\n- [x] done\n")
        self.assertIn('<input type="checkbox" disabled>', output)
        self.assertIn('<input type="checkbox" disabled checked>', output)
        self.assertNotIn('<input type="checkbox" checked disabled>', output)

    # -- tables -------------------------------------------------------------

    def test_table_centres_every_cell(self):
        self.assert_html(
            "| A | B |\n"
            "|---|:---:|\n"
            "| 1 | 2 |\n",
            "<table>\n"
            "\t<tr>\n"
            '\t\t<th align="center">\n'
            "\t\t\tA\n"
            "\t\t</th>\n"
            '\t\t<th align="center">\n'
            "\t\t\tB\n"
            "\t\t</th>\n"
            "\t</tr>\n"
            "\t<tr>\n"
            '\t\t<td align="center">\n'
            "\t\t\t1\n"
            "\t\t</td>\n"
            '\t\t<td align="center">\n'
            "\t\t\t2\n"
            "\t\t</td>\n"
            "\t</tr>\n"
            "</table>\n",
        )

    def test_table_supports_inline_markdown_and_escaped_pipes(self):
        self.assert_html(
            "| Name | Value |\n"
            "| --- | --- |\n"
            "| **x** | `a\\|b` |\n",
            "<table>\n"
            "\t<tr>\n"
            '\t\t<th align="center">\n'
            "\t\t\tName\n"
            "\t\t</th>\n"
            '\t\t<th align="center">\n'
            "\t\t\tValue\n"
            "\t\t</th>\n"
            "\t</tr>\n"
            "\t<tr>\n"
            '\t\t<td align="center">\n'
            "\t\t\t<strong>x</strong>\n"
            "\t\t</td>\n"
            '\t\t<td align="center">\n'
            "\t\t\t<code>a|b</code>\n"
            "\t\t</td>\n"
            "\t</tr>\n"
            "</table>\n",
        )

    def test_table_has_no_thead_or_tbody(self):
        output = self.convert("| A |\n| --- |\n| 1 |\n")
        self.assertNotIn("<thead", output)
        self.assertNotIn("</thead>", output)
        self.assertNotIn("<tbody", output)
        self.assertNotIn("</tbody>", output)

    def test_table_without_body(self):
        self.assert_html(
            "| A |\n| --- |\n",
            "<table>\n"
            "\t<tr>\n"
            '\t\t<th align="center">\n'
            "\t\t\tA\n"
            "\t\t</th>\n"
            "\t</tr>\n"
            "</table>\n",
        )

    # -- footnotes ----------------------------------------------------------

    def test_footnotes_are_numbered_in_reference_order(self):
        self.assert_html(
            "Alpha[^one] beta[^two].\n"
            "\n"
            "[^two]: second note\n"
            "[^one]: first note\n",
            "<p>\n"
            '\tAlpha<sup><a href="#one">[1]</a></sup> '
            'beta<sup><a href="#two">[2]</a></sup>.\n'
            "</p>\n"
            '<p id="one">\n'
            "\t[1] first note\n"
            "</p>\n"
            '<p id="two">\n'
            "\t[2] second note\n"
            "</p>\n",
        )

    def test_repeated_footnote_reference_keeps_number(self):
        self.assert_html(
            "A[^x] and B[^x].\n\n[^x]: a note\n",
            "<p>\n"
            '\tA<sup><a href="#x">[1]</a></sup> and '
            'B<sup><a href="#x">[1]</a></sup>.\n'
            "</p>\n"
            '<p id="x">\n'
            "\t[1] a note\n"
            "</p>\n",
        )

    def test_footnote_content_supports_inline_markdown(self):
        self.assert_html(
            "Text[^n].\n\n[^n]: **important** note\n",
            "<p>\n"
            '\tText<sup><a href="#n">[1]</a></sup>.\n'
            "</p>\n"
            '<p id="n">\n'
            "\t[1] <strong>important</strong> note\n"
            "</p>\n",
        )

    def test_multiline_footnote_definition(self):
        self.assert_html(
            "Text[^n].\n\n[^n]: first part\n    second part\n",
            "<p>\n"
            '\tText<sup><a href="#n">[1]</a></sup>.\n'
            "</p>\n"
            '<p id="n">\n'
            "\t[1] first part second part\n"
            "</p>\n",
        )

    def test_footnote_reference_inside_list_item(self):
        self.assert_html(
            "- item[^x]\n\n[^x]: A note.\n",
            "<ul>\n"
            "\t<li>\n"
            '\t\titem<sup><a href="#x">[1]</a></sup>\n'
            "\t</li>\n"
            "</ul>\n"
            '<p id="x">\n'
            "\t[1] A note.\n"
            "</p>\n",
        )

    # -- 80-character wrapping ---------------------------------------------

    def test_long_paragraph_wraps_at_last_space(self):
        words = ["word"] * 21
        expected = (
            "<p>\n"
            "\t" + " ".join(words[:20]) + "\n"
            "\t" + words[20] + "\n"
            "</p>\n"
        )
        self.assert_html(" ".join(words) + "\n", expected)

    def test_wrapping_counts_non_whitespace_characters_only(self):
        words = ["word"] * 20
        expected = "<p>\n\t" + " ".join(words) + "\n</p>\n"
        self.assert_html(" ".join(words) + "\n", expected)

    def test_wrapping_breaks_before_exceeding_limit(self):
        words = ["abcdefghijk"] * 8
        expected = (
            "<p>\n"
            "\t" + " ".join(words[:7]) + "\n"
            "\t" + words[7] + "\n"
            "</p>\n"
        )
        self.assert_html(" ".join(words) + "\n", expected)

    def test_wrapped_lines_keep_their_indentation(self):
        words = ["x"] * 81
        expected = (
            "<ul>\n"
            "\t<li>\n"
            "\t\t" + " ".join(words[:80]) + "\n"
            "\t\t" + words[80] + "\n"
            "\t</li>\n"
            "</ul>\n"
        )
        self.assert_html("- " + " ".join(words) + "\n", expected)

    def test_wrapping_does_not_split_inline_elements(self):
        source = (
            "alpha beta **gamma delta** epsilon zeta eta theta iota kappa "
            "lambda mu nu xi omicron\n"
        )
        output = self.convert(source)
        self.assertIn("<strong>gamma delta</strong>", output)
        self.assertEqual(output.count("<strong>"), 1)
        self.assertEqual(output.count("</strong>"), 1)

    def test_wrapping_counts_tags_as_zero_width(self):
        source = "**" + ("a" * 70) + "** tail\n"
        self.assert_html(
            source,
            "<p>\n\t<strong>%s</strong> tail\n</p>\n" % ("a" * 70),
        )

    def test_wrapping_uses_a_plain_newline_not_br(self):
        output = self.convert(" ".join(["word"] * 21) + "\n")
        self.assertNotIn("<br>", output)
        self.assertNotIn("<br/>", output)


if __name__ == "__main__":
    unittest.main()
