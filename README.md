# Markdown to HTML Converter

A dependency-free Markdown to HTML converter written in Python. It reads
Markdown from standard input and writes an HTML fragment to standard output.

## Usage

```sh
python3 md2html.py < input.md > output.html
```

`main.py` is provided as an equivalent entry point:

```sh
python3 main.py < input.md
```

## Supported Markdown

- ATX and setext headings
- paragraphs and hard line breaks
- emphasis, strong emphasis, inline code
- `~~deletion~~`, `==highlight==`, `++insertion++`, `^^insertion^^`,
  `~subscript~`, `^superscript^`, and `--small--`
- links, images and autolinks
- ordered, unordered and nested lists
- read-only task list checkboxes (`- [ ]` and `- [x]`)
- pipe tables with alignment
- block quotes
- fenced and indented code blocks
- horizontal rules

## Output formatting

- Every element starts on a new line.
- Nested elements are indented with one tab per depth.
- Text starts on a new line, indented one tab deeper than its element.
- `b`, `strong`, `i`, `em`, `mark`, `small`, `del`, `ins`, `sub` and `sup`
  stay on the same line as the surrounding text.
- Text rows longer than 80 characters are wrapped at the last space before
  the limit using a literal newline (not `<br>`).

## Tests

The tests are blackbox tests and run the converter as a separate process:

```sh
python3 -m unittest -v
```
