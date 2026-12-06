#!/usr/bin/env python3
"""Black-box tests for md2html.py.

The converter is always executed as a separate process.  Tests only feed
Markdown to stdin and inspect stdout, so they do not depend on any internal
function or data structure.
"""

import os
import subprocess
import sys
import unittest


CONVERTER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "md2html.py")


class ConverterBlackBoxTests(unittest.TestCase):
    def run_converter(self, markdown):
        process = subprocess.run(
            [sys.executable, CONVERTER],
            input=markdown,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(
            process.returncode,
            0,
            "converter failed with stderr:\n{}".format(process.stderr),
        )
        return process.stdout

    def assert_converts(self, markdown, expected):
        """Assert the complete stdout, including its final newline."""
        expected_output = expected + "\n" if expected else ""
        self.assertEqual(self.run_converter(markdown), expected_output)

    def test_empty_input_produces_no_output(self):
        self.assert_converts("", "")

    def test_blank_input_produces_no_output(self):
        self.assert_converts("\n\n   \n\n", "")

    def test_short_paragraph_is_on_one_line(self):
        self.assert_converts("Hi", "<p>Hi</p>")

    def test_long_paragraph_is_split_and_indented(self):
        markdown = "Hello world, this is a simple paragraph."
        expected = (
            "<p>\n"
            "\tHello world, this is a simple paragraph.\n"
            "</p>"
        )
        self.assert_converts(markdown, expected)

    def test_atx_headings(self):
        markdown = "# Hello\n## World\n"
        expected = "<h1>Hello</h1>\n<h2>World</h2>"
        self.assert_converts(markdown, expected)

    def test_setext_headings(self):
        markdown = "Title\n=====\n\nSubtitle\n--------\n"
        expected = "<h1>Title</h1>\n<h2>Subtitle</h2>"
        self.assert_converts(markdown, expected)

    def test_emphasis_and_inline_code(self):
        markdown = "This is **bold** and *italic* and `code`."
        expected = (
            "<p>\n"
            "\tThis is <strong>bold</strong> and <em>italic</em> and <code>code</code>.\n"
            "</p>"
        )
        self.assert_converts(markdown, expected)

    def test_strikethrough(self):
        markdown = "~~gone~~"
        expected = "<p><del>gone</del></p>"
        self.assert_converts(markdown, expected)

    def test_link(self):
        markdown = "[OpenAI](https://openai.com)"
        expected = (
            "<p>\n"
            '\t<a href="https://openai.com">OpenAI</a>\n'
            "</p>"
        )
        self.assert_converts(markdown, expected)

    def test_link_with_title(self):
        markdown = '[Example](https://example.com "The example")'
        expected = (
            "<p>\n"
            '\t<a href="https://example.com" title="The example">Example</a>\n'
            "</p>"
        )
        self.assert_converts(markdown, expected)

    def test_short_image_fits_on_one_line(self):
        self.assert_converts("![a](b)", '<p><img src="b" alt="a"></p>')

    def test_long_image_is_split(self):
        markdown = "![logo](https://example.com/logo.png)"
        expected = (
            "<p>\n"
            '\t<img src="https://example.com/logo.png" alt="logo">\n'
            "</p>"
        )
        self.assert_converts(markdown, expected)

    def test_hard_line_break(self):
        markdown = "line one  \nline two"
        self.assert_converts(markdown, "<p>line one<br>line two</p>")

    def test_unordered_list_with_three_items(self):
        markdown = "- one\n- two\n- three\n"
        expected = (
            "<ul>\n"
            "\t<li>one</li>\n"
            "\t<li>two</li>\n"
            "\t<li>three</li>\n"
            "</ul>"
        )
        self.assert_converts(markdown, expected)

    def test_two_short_list_items_can_share_a_line(self):
        markdown = "- a\n- b\n"
        expected = "<ul><li>a</li><li>b</li></ul>"
        self.assert_converts(markdown, expected)

    def test_ordered_list_with_three_items(self):
        markdown = "1. one\n2. two\n3. three\n"
        expected = (
            "<ol>\n"
            "\t<li>one</li>\n"
            "\t<li>two</li>\n"
            "\t<li>three</li>\n"
            "</ol>"
        )
        self.assert_converts(markdown, expected)

    def test_ordered_list_start_number(self):
        markdown = "3. three\n4. four\n"
        expected = (
            '<ol start="3">\n'
            "\t<li>three</li>\n"
            "\t<li>four</li>\n"
            "</ol>"
        )
        self.assert_converts(markdown, expected)

    def test_nested_list_is_indented(self):
        markdown = "- one\n  - nested\n- two\n"
        expected = (
            "<ul>\n"
            "\t<li>\n"
            "\t\tone\n"
            "\t\t<ul><li>nested</li></ul>\n"
            "\t</li>\n"
            "\t<li>two</li>\n"
            "</ul>"
        )
        self.assert_converts(markdown, expected)

    def test_blockquote(self):
        markdown = "> Hello\n"
        expected = (
            "<blockquote>\n"
            "\t<p>Hello</p>\n"
            "</blockquote>"
        )
        self.assert_converts(markdown, expected)

    def test_nested_blockquote(self):
        markdown = "> outer\n>\n> > inner\n"
        expected = (
            "<blockquote>\n"
            "\t<p>outer</p>\n"
            "\t<blockquote>\n"
            "\t\t<p>inner</p>\n"
            "\t</blockquote>\n"
            "</blockquote>"
        )
        self.assert_converts(markdown, expected)

    def test_fenced_code_block_with_language(self):
        markdown = "```python\nprint('hi')\n```\n"
        expected = (
            '<pre><code class="language-python">print(\'hi\')</code></pre>'
        )
        self.assert_converts(markdown, expected)

    def test_fenced_code_block_escapes_html(self):
        markdown = "```\n<div> & </div>\n```\n"
        expected = "<pre><code>&lt;div&gt; &amp; &lt;/div&gt;</code></pre>"
        self.assert_converts(markdown, expected)

    def test_horizontal_rule(self):
        self.assert_converts("---\n", "<hr>")

    def test_html_is_escaped_in_paragraph(self):
        markdown = "<script>alert('x')</script>"
        expected = (
            "<p>\n"
            "\t&lt;script&gt;alert('x')&lt;/script&gt;\n"
            "</p>"
        )
        self.assert_converts(markdown, expected)

    def test_autolink(self):
        markdown = "<https://example.com>"
        expected = (
            "<p>\n"
            '\t<a href="https://example.com">https://example.com</a>\n'
            "</p>"
        )
        self.assert_converts(markdown, expected)

    def test_mixed_document(self):
        markdown = (
            "# Title\n"
            "\n"
            "A short intro.\n"
            "\n"
            "- first\n"
            "- second\n"
            "- third\n"
        )
        expected = (
            "<h1>Title</h1>\n"
            "<p>A short intro.</p>\n"
            "<ul>\n"
            "\t<li>first</li>\n"
            "\t<li>second</li>\n"
            "\t<li>third</li>\n"
            "</ul>"
        )
        self.assert_converts(markdown, expected)

    def test_nested_elements_use_one_tab_per_depth(self):
        markdown = "> This quotation is long enough to be expanded.\n"
        lines = self.run_converter(markdown).splitlines()
        self.assertEqual(lines[0], "<blockquote>")
        self.assertTrue(lines[1].startswith("\t<p>"))
        self.assertTrue(lines[2].startswith("\t\tThis quotation"))
        self.assertTrue(lines[3].startswith("\t</p>"))
        self.assertEqual(lines[4], "</blockquote>")


if __name__ == "__main__":
    unittest.main()
