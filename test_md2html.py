"""Unit tests for the Markdown to HTML converter."""

import os
import subprocess
import sys
import unittest

from md2html import markdown_to_html


class HeadingTests(unittest.TestCase):
    def test_all_heading_levels(self):
        for level in range(1, 7):
            markdown = "{} Heading {}".format("#" * level, level)
            self.assertEqual(
                markdown_to_html(markdown),
                "<h{0}>Heading {0}</h{0}>".format(level),
            )

    def test_heading_with_emphasis(self):
        self.assertEqual(
            markdown_to_html("## A **bold** title"),
            "<h2>A <strong>bold</strong> title</h2>",
        )

    def test_heading_closing_hashes_are_removed(self):
        self.assertEqual(markdown_to_html("### Title ###"), "<h3>Title</h3>")


class ParagraphTests(unittest.TestCase):
    def test_empty_input(self):
        self.assertEqual(markdown_to_html(""), "")

    def test_whitespace_only_input(self):
        self.assertEqual(markdown_to_html("  \n\n \n"), "")

    def test_simple_paragraph(self):
        self.assertEqual(markdown_to_html("Hello, world!"), "<p>Hello, world!</p>")

    def test_paragraph_lines_are_joined(self):
        self.assertEqual(
            markdown_to_html("first line\nsecond line"),
            "<p>first line\nsecond line</p>",
        )

    def test_separate_paragraphs(self):
        self.assertEqual(
            markdown_to_html("one\n\ntwo"),
            "<p>one</p>\n<p>two</p>",
        )

    def test_hard_line_break(self):
        self.assertEqual(
            markdown_to_html("line one  \nline two"),
            "<p>line one<br />\nline two</p>",
        )

    def test_backslash_line_break(self):
        self.assertEqual(
            markdown_to_html("line one\\\nline two"),
            "<p>line one<br />\nline two</p>",
        )


class InlineTests(unittest.TestCase):
    def test_bold(self):
        self.assertEqual(
            markdown_to_html("This is **bold**."),
            "<p>This is <strong>bold</strong>.</p>",
        )

    def test_bold_with_underscores(self):
        self.assertEqual(
            markdown_to_html("This is __bold__."),
            "<p>This is <strong>bold</strong>.</p>",
        )

    def test_italic(self):
        self.assertEqual(
            markdown_to_html("This is *italic*."),
            "<p>This is <em>italic</em>.</p>",
        )

    def test_italic_with_underscores(self):
        self.assertEqual(
            markdown_to_html("This is _italic_."),
            "<p>This is <em>italic</em>.</p>",
        )

    def test_bold_and_italic_together(self):
        self.assertEqual(
            markdown_to_html("***both***"),
            "<p><strong><em>both</em></strong></p>",
        )

    def test_strikethrough(self):
        self.assertEqual(
            markdown_to_html("~~gone~~"),
            "<p><del>gone</del></p>",
        )

    def test_inline_code(self):
        self.assertEqual(
            markdown_to_html("Use `print()` here."),
            "<p>Use <code>print()</code> here.</p>",
        )

    def test_inline_code_is_not_formatted(self):
        self.assertEqual(
            markdown_to_html("`**not bold**`"),
            "<p><code>**not bold**</code></p>",
        )

    def test_inline_code_escapes_html(self):
        self.assertEqual(
            markdown_to_html("`a < b && c > d`"),
            "<p><code>a &lt; b &amp;&amp; c &gt; d</code></p>",
        )

    def test_link(self):
        self.assertEqual(
            markdown_to_html("[OpenAI](https://openai.com)"),
            '<p><a href="https://openai.com">OpenAI</a></p>',
        )

    def test_link_with_title(self):
        self.assertEqual(
            markdown_to_html('[OpenAI](https://openai.com "Website")'),
            '<p><a href="https://openai.com" title="Website">OpenAI</a></p>',
        )

    def test_link_text_can_be_emphasized(self):
        self.assertEqual(
            markdown_to_html("[**bold link**](https://example.com)"),
            '<p><a href="https://example.com"><strong>bold link</strong></a></p>',
        )

    def test_link_url_is_escaped(self):
        self.assertEqual(
            markdown_to_html("[x](https://example.com/?a=1&b=2)"),
            '<p><a href="https://example.com/?a=1&amp;b=2">x</a></p>',
        )

    def test_image(self):
        self.assertEqual(
            markdown_to_html("![alt text](picture.png)"),
            '<p><img src="picture.png" alt="alt text" /></p>',
        )

    def test_image_with_title(self):
        self.assertEqual(
            markdown_to_html('![alt](picture.png "A picture")'),
            '<p><img src="picture.png" alt="alt" title="A picture" /></p>',
        )

    def test_html_is_escaped(self):
        self.assertEqual(
            markdown_to_html('<script>alert("x")</script>'),
            "<p>&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;</p>",
        )


class CodeBlockTests(unittest.TestCase):
    def test_fenced_code_block(self):
        markdown = "```\nprint(1 < 2)\n```"
        self.assertEqual(
            markdown_to_html(markdown),
            "<pre><code>print(1 &lt; 2)\n</code></pre>",
        )

    def test_fenced_code_block_with_language(self):
        markdown = "```python\nprint(1)\n```"
        self.assertEqual(
            markdown_to_html(markdown),
            '<pre><code class="language-python">print(1)\n</code></pre>',
        )

    def test_fenced_code_block_keeps_markdown(self):
        markdown = "```\n# not a heading\n**not bold**\n```"
        self.assertEqual(
            markdown_to_html(markdown),
            "<pre><code># not a heading\n**not bold**\n</code></pre>",
        )

    def test_indented_code_block(self):
        self.assertEqual(
            markdown_to_html("    code line"),
            "<pre><code>code line\n</code></pre>",
        )


class ListTests(unittest.TestCase):
    def test_unordered_list(self):
        self.assertEqual(
            markdown_to_html("- one\n- two\n- three"),
            "<ul>\n<li>one</li>\n<li>two</li>\n<li>three</li>\n</ul>",
        )

    def test_unordered_list_with_other_markers(self):
        self.assertEqual(
            markdown_to_html("* one\n+ two"),
            "<ul>\n<li>one</li>\n<li>two</li>\n</ul>",
        )

    def test_ordered_list(self):
        self.assertEqual(
            markdown_to_html("1. one\n2. two"),
            "<ol>\n<li>one</li>\n<li>two</li>\n</ol>",
        )

    def test_ordered_list_starting_at_other_number(self):
        self.assertEqual(
            markdown_to_html("3. three\n4. four"),
            '<ol start="3">\n<li>three</li>\n<li>four</li>\n</ol>',
        )

    def test_list_item_with_inline_formatting(self):
        self.assertEqual(
            markdown_to_html("- **bold** item"),
            "<ul>\n<li><strong>bold</strong> item</li>\n</ul>",
        )

    def test_nested_unordered_list(self):
        markdown = "- a\n  - b\n  - c\n- d"
        self.assertEqual(
            markdown_to_html(markdown),
            "<ul>\n"
            "<li>a\n<ul>\n<li>b</li>\n<li>c</li>\n</ul></li>\n"
            "<li>d</li>\n"
            "</ul>",
        )

    def test_blank_line_between_list_items(self):
        self.assertEqual(
            markdown_to_html("- one\n\n- two"),
            "<ul>\n<li>one</li>\n<li>two</li>\n</ul>",
        )

    def test_list_ends_before_paragraph(self):
        self.assertEqual(
            markdown_to_html("- item\n\nparagraph"),
            "<ul>\n<li>item</li>\n</ul>\n<p>paragraph</p>",
        )


class BlockTests(unittest.TestCase):
    def test_horizontal_rule(self):
        self.assertEqual(markdown_to_html("---"), "<hr />")

    def test_blockquote(self):
        self.assertEqual(
            markdown_to_html("> quoted\n> text"),
            "<blockquote>\n<p>quoted\ntext</p>\n</blockquote>",
        )

    def test_blockquote_with_inline_formatting(self):
        self.assertEqual(
            markdown_to_html("> **important**"),
            "<blockquote>\n<p><strong>important</strong></p>\n</blockquote>",
        )

    def test_table(self):
        markdown = (
            "| Name | Age |\n"
            "| :--- | ---: |\n"
            "| Alice | 30 |\n"
            "| Bob | 25 |"
        )
        expected = (
            "<table>\n"
            "<thead>\n"
            "<tr><th style=\"text-align: left\">Name</th><th style=\"text-align: right\">Age</th></tr>\n"
            "</thead>\n"
            "<tbody>\n"
            "<tr><td style=\"text-align: left\">Alice</td><td style=\"text-align: right\">30</td></tr>\n"
            "<tr><td style=\"text-align: left\">Bob</td><td style=\"text-align: right\">25</td></tr>\n"
            "</tbody>\n"
            "</table>"
        )
        self.assertEqual(markdown_to_html(markdown), expected)

    def test_table_center_alignment(self):
        markdown = "| A |\n| :---: |\n| x |"
        self.assertIn('<th style="text-align: center">A</th>', markdown_to_html(markdown))


class CommandLineTests(unittest.TestCase):
    def test_stdin_to_stdout(self):
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "md2html.py")
        result = subprocess.run(
            [sys.executable, script],
            input="# Hello\n\nThis is **Markdown**.\n",
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout,
            "<h1>Hello</h1>\n<p>This is <strong>Markdown</strong>.</p>\n",
        )

    def test_empty_stdin(self):
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "md2html.py")
        result = subprocess.run(
            [sys.executable, script], input="", capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
