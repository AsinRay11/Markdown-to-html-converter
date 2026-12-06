#!/usr/bin/env python3
"""Unit tests for md2html.

Run with::

    python -m unittest -v
"""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

from md2html import convert, markdown_to_html

PROGRAM = Path(__file__).with_name("md2html.py")


class TestHeadings(unittest.TestCase):
    def test_atx_levels(self):
        self.assertEqual(convert("# H1"), "<h1>H1</h1>")
        self.assertEqual(convert("## H2"), "<h2>H2</h2>")
        self.assertEqual(convert("### H3"), "<h3>H3</h3>")
        self.assertEqual(convert("#### H4"), "<h4>H4</h4>")
        self.assertEqual(convert("##### H5"), "<h5>H5</h5>")
        self.assertEqual(convert("###### H6"), "<h6>H6</h6>")

    def test_seven_hashes_is_a_paragraph(self):
        self.assertEqual(convert("####### nope"), "<p>####### nope</p>")

    def test_closing_hashes_are_removed(self):
        self.assertEqual(convert("## Heading ##"), "<h2>Heading</h2>")
        self.assertEqual(convert("## Heading#"), "<h2>Heading#</h2>")

    def test_empty_heading(self):
        self.assertEqual(convert("#"), "<h1></h1>")

    def test_setext_headings(self):
        self.assertEqual(convert("Title\n====="), "<h1>Title</h1>")
        self.assertEqual(convert("Title\n-----"), "<h2>Title</h2>")

    def test_inline_markup_in_heading(self):
        self.assertEqual(
            convert("## Hello *world*"), "<h2>Hello <em>world</em></h2>"
        )


class TestParagraphs(unittest.TestCase):
    def test_single_paragraph(self):
        self.assertEqual(convert("Hello, world!"), "<p>Hello, world!</p>")

    def test_blank_line_separates_paragraphs(self):
        self.assertEqual(
            convert("First\n\nSecond"), "<p>First</p>\n<p>Second</p>"
        )

    def test_soft_line_break_is_preserved(self):
        self.assertEqual(convert("line one\nline two"), "<p>line one\nline two</p>")

    def test_hard_break_with_two_spaces(self):
        self.assertEqual(convert("line one  \nline two"), "<p>line one<br />\nline two</p>")

    def test_hard_break_with_backslash(self):
        self.assertEqual(convert("line one\\\nline two"), "<p>line one<br />\nline two</p>")

    def test_extra_blank_lines_are_ignored(self):
        self.assertEqual(convert("\n\nText\n\n\n"), "<p>Text</p>")

    def test_empty_input(self):
        self.assertEqual(convert(""), "")

    def test_whitespace_only_input(self):
        self.assertEqual(convert("   \n\t\n"), "")


class TestInlineFormatting(unittest.TestCase):
    def test_emphasis_star(self):
        self.assertEqual(convert("*em*"), "<p><em>em</em></p>")

    def test_emphasis_underscore(self):
        self.assertEqual(convert("_em_"), "<p><em>em</em></p>")

    def test_strong_star(self):
        self.assertEqual(convert("**strong**"), "<p><strong>strong</strong></p>")

    def test_strong_underscore(self):
        self.assertEqual(convert("__strong__"), "<p><strong>strong</strong></p>")

    def test_strong_and_emphasis(self):
        self.assertEqual(
            convert("***both***"), "<p><em><strong>both</strong></em></p>"
        )

    def test_nested_emphasis(self):
        self.assertEqual(
            convert("**bold *italic***"),
            "<p><strong>bold <em>italic</em></strong></p>",
        )
        self.assertEqual(
            convert("*italic **bold** text*"),
            "<p><em>italic <strong>bold</strong> text</em></p>",
        )

    def test_emphasis_can_span_lines(self):
        self.assertEqual(
            convert("*one\ntwo*"), "<p><em>one\ntwo</em></p>"
        )

    def test_strikethrough(self):
        self.assertEqual(convert("~~gone~~"), "<p><del>gone</del></p>")

    def test_intraword_underscores_are_literal(self):
        self.assertEqual(convert("snake_case_name"), "<p>snake_case_name</p>")

    def test_backslash_escapes(self):
        self.assertEqual(convert(r"\*not em\*"), "<p>*not em*</p>")
        self.assertEqual(convert(r"\`not code\`"), "<p>`not code`</p>")

    def test_inline_code(self):
        self.assertEqual(convert("`code`"), "<p><code>code</code></p>")

    def test_inline_code_is_escaped(self):
        self.assertEqual(
            convert("`<b> & stuff`"),
            "<p><code>&lt;b&gt; &amp; stuff</code></p>",
        )

    def test_inline_code_does_not_parse_markdown(self):
        self.assertEqual(
            convert("`*not em*`"), "<p><code>*not em*</code></p>"
        )

    def test_inline_code_with_backticks(self):
        self.assertEqual(
            convert("``a ` b``"), "<p><code>a ` b</code></p>"
        )

    def test_ampersand_and_angle_brackets_are_escaped(self):
        self.assertEqual(convert("a & b < c"), "<p>a &amp; b &lt; c</p>")

    def test_raw_html_is_escaped(self):
        self.assertEqual(
            convert("<div>hi</div>"), "<p>&lt;div&gt;hi&lt;/div&gt;</p>"
        )


class TestLinksAndImages(unittest.TestCase):
    def test_link(self):
        self.assertEqual(
            convert("[OpenAI](https://openai.com)"),
            '<p><a href="https://openai.com">OpenAI</a></p>',
        )

    def test_link_with_title(self):
        self.assertEqual(
            convert('[OpenAI](https://openai.com "Site")'),
            '<p><a href="https://openai.com" title="Site">OpenAI</a></p>',
        )

    def test_link_with_inline_markup(self):
        self.assertEqual(
            convert("[**bold**](https://example.com)"),
            '<p><a href="https://example.com"><strong>bold</strong></a></p>',
        )

    def test_link_destination_with_parentheses(self):
        self.assertEqual(
            convert("[x](https://example.com/a_(b))"),
            '<p><a href="https://example.com/a_(b)">x</a></p>',
        )

    def test_image(self):
        self.assertEqual(
            convert("![alt](image.png)"),
            '<p><img src="image.png" alt="alt" /></p>',
        )

    def test_image_with_title(self):
        self.assertEqual(
            convert("![alt](image.png 'Title')"),
            '<p><img src="image.png" alt="alt" title="Title" /></p>',
        )

    def test_image_alt_strips_markup(self):
        self.assertEqual(
            convert("![alt *text*](image.png)"),
            '<p><img src="image.png" alt="alt text" /></p>',
        )

    def test_autolink_url(self):
        self.assertEqual(
            convert("<https://example.com>"),
            '<p><a href="https://example.com">https://example.com</a></p>',
        )

    def test_autolink_email(self):
        self.assertEqual(
            convert("<me@example.com>"),
            '<p><a href="mailto:me@example.com">me@example.com</a></p>',
        )


class TestCodeBlocks(unittest.TestCase):
    def test_fenced_code(self):
        self.assertEqual(
            convert("```\ncode\n```"),
            "<pre><code>code\n</code></pre>",
        )

    def test_fenced_code_with_language(self):
        self.assertEqual(
            convert("```python\nprint('hi')\n```"),
            '<pre><code class="language-python">print(\'hi\')\n</code></pre>',
        )

    def test_tilde_fence(self):
        self.assertEqual(
            convert("~~~\ncode\n~~~"), "<pre><code>code\n</code></pre>"
        )

    def test_fenced_code_is_escaped(self):
        self.assertEqual(
            convert("```\n<tag> & \"q\"\n```"),
            "<pre><code>&lt;tag&gt; &amp; \"q\"\n</code></pre>",
        )

    def test_fenced_code_keeps_markdown_literal(self):
        self.assertEqual(
            convert("```\n*not em*\n```"),
            "<pre><code>*not em*\n</code></pre>",
        )

    def test_indented_code(self):
        self.assertEqual(
            convert("    line one\n    line two"),
            "<pre><code>line one\nline two\n</code></pre>",
        )


class TestLists(unittest.TestCase):
    def test_unordered_list(self):
        self.assertEqual(
            convert("- one\n- two"),
            "<ul>\n<li>one</li>\n<li>two</li>\n</ul>",
        )

    def test_unordered_list_markers(self):
        self.assertEqual(
            convert("* one\n+ two"),
            "<ul>\n<li>one</li>\n<li>two</li>\n</ul>",
        )

    def test_ordered_list(self):
        self.assertEqual(
            convert("1. one\n2. two"),
            "<ol>\n<li>one</li>\n<li>two</li>\n</ol>",
        )

    def test_ordered_list_start(self):
        self.assertEqual(
            convert("3. three\n4. four"),
            '<ol start="3">\n<li>three</li>\n<li>four</li>\n</ol>',
        )

    def test_nested_unordered_list(self):
        self.assertEqual(
            convert("- one\n  - nested\n  - nested2\n- two"),
            "<ul>\n"
            "<li>one\n"
            "<ul>\n"
            "<li>nested</li>\n"
            "<li>nested2</li>\n"
            "</ul></li>\n"
            "<li>two</li>\n"
            "</ul>",
        )

    def test_nested_ordered_list(self):
        self.assertEqual(
            convert("1. a\n   1. b\n   2. c\n2. d"),
            "<ol>\n"
            "<li>a\n"
            "<ol>\n"
            "<li>b</li>\n"
            "<li>c</li>\n"
            "</ol></li>\n"
            "<li>d</li>\n"
            "</ol>",
        )

    def test_loose_list_keeps_paragraphs(self):
        self.assertEqual(
            convert("- a\n\n- b"),
            "<ul>\n<li><p>a</p></li>\n<li><p>b</p></li>\n</ul>",
        )

    def test_item_with_second_paragraph(self):
        self.assertEqual(
            convert("- a\n\n  second\n- b"),
            "<ul>\n"
            "<li><p>a</p>\n<p>second</p></li>\n"
            "<li><p>b</p></li>\n"
            "</ul>",
        )

    def test_inline_markup_in_list_item(self):
        self.assertEqual(
            convert("- **bold** item"),
            "<ul>\n<li><strong>bold</strong> item</li>\n</ul>",
        )

    def test_lazy_continuation(self):
        self.assertEqual(
            convert("- item\ncontinued"),
            "<ul>\n<li>item\ncontinued</li>\n</ul>",
        )

    def test_list_ends_before_heading(self):
        self.assertEqual(
            convert("- item\n# Heading"),
            "<ul>\n<li>item</li>\n</ul>\n<h1>Heading</h1>",
        )


class TestBlockquotes(unittest.TestCase):
    def test_blockquote(self):
        self.assertEqual(
            convert("> quote"),
            "<blockquote>\n<p>quote</p>\n</blockquote>",
        )

    def test_blockquote_multiple_lines(self):
        self.assertEqual(
            convert("> one\n> two"),
            "<blockquote>\n<p>one\ntwo</p>\n</blockquote>",
        )

    def test_nested_blockquote(self):
        self.assertEqual(
            convert("> outer\n> > inner"),
            "<blockquote>\n"
            "<p>outer</p>\n"
            "<blockquote>\n"
            "<p>inner</p>\n"
            "</blockquote>\n"
            "</blockquote>",
        )

    def test_blockquote_with_multiple_paragraphs(self):
        self.assertEqual(
            convert("> one\n>\n> two"),
            "<blockquote>\n<p>one</p>\n<p>two</p>\n</blockquote>",
        )


class TestHorizontalRules(unittest.TestCase):
    def test_dashes(self):
        self.assertEqual(convert("---"), "<hr />")

    def test_stars(self):
        self.assertEqual(convert("* * *"), "<hr />")

    def test_underscores(self):
        self.assertEqual(convert("___"), "<hr />")


class TestTables(unittest.TestCase):
    def test_basic_table(self):
        self.assertEqual(
            convert("| a | b |\n|---|---|\n| 1 | 2 |"),
            "<table>\n"
            "<thead>\n"
            "<tr>\n"
            "<th>a</th>\n"
            "<th>b</th>\n"
            "</tr>\n"
            "</thead>\n"
            "<tbody>\n"
            "<tr>\n"
            "<td>1</td>\n"
            "<td>2</td>\n"
            "</tr>\n"
            "</tbody>\n"
            "</table>",
        )

    def test_table_alignment(self):
        self.assertEqual(
            convert("| l | c | r |\n|:--|:-:|--:|\n| 1 | 2 | 3 |"),
            "<table>\n"
            "<thead>\n"
            "<tr>\n"
            '<th style="text-align: left">l</th>\n'
            '<th style="text-align: center">c</th>\n'
            '<th style="text-align: right">r</th>\n'
            "</tr>\n"
            "</thead>\n"
            "<tbody>\n"
            "<tr>\n"
            '<td style="text-align: left">1</td>\n'
            '<td style="text-align: center">2</td>\n'
            '<td style="text-align: right">3</td>\n'
            "</tr>\n"
            "</tbody>\n"
            "</table>",
        )

    def test_table_without_body(self):
        self.assertEqual(
            convert("| a |\n|---|"),
            "<table>\n"
            "<thead>\n"
            "<tr>\n"
            "<th>a</th>\n"
            "</tr>\n"
            "</thead>\n"
            "</table>",
        )

    def test_escaped_pipe_in_cell(self):
        self.assertEqual(
            convert("| a |\n|---|\n| x \\| y |"),
            "<table>\n"
            "<thead>\n"
            "<tr>\n"
            "<th>a</th>\n"
            "</tr>\n"
            "</thead>\n"
            "<tbody>\n"
            "<tr>\n"
            "<td>x | y</td>\n"
            "</tr>\n"
            "</tbody>\n"
            "</table>",
        )


class TestDocumentAndMisc(unittest.TestCase):
    def test_mixed_document(self):
        source = (
            "# Title\n"
            "\n"
            "Intro with **bold** text.\n"
            "\n"
            "- one\n"
            "- two\n"
            "\n"
            "> note\n"
        )
        self.assertEqual(
            convert(source),
            "<h1>Title</h1>\n"
            "<p>Intro with <strong>bold</strong> text.</p>\n"
            "<ul>\n<li>one</li>\n<li>two</li>\n</ul>\n"
            "<blockquote>\n<p>note</p>\n</blockquote>",
        )

    def test_crlf_input(self):
        self.assertEqual(
            convert("# Title\r\n\r\nText\r\n"),
            "<h1>Title</h1>\n<p>Text</p>",
        )

    def test_unicode(self):
        self.assertEqual(convert("café — naïve"), "<p>café — naïve</p>")

    def test_markdown_to_html_alias(self):
        self.assertEqual(markdown_to_html("# Hi"), "<h1>Hi</h1>")


class TestCommandLine(unittest.TestCase):
    def run_program(self, stdin: str):
        return subprocess.run(
            [sys.executable, str(PROGRAM)],
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_stdin_to_stdout(self):
        result = self.run_program("# Hello\n\nWorld\n")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "<h1>Hello</h1>\n<p>World</p>\n")
        self.assertEqual(result.stderr, "")

    def test_empty_input_produces_empty_output(self):
        result = self.run_program("")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
