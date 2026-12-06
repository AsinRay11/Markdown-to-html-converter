# Markdown to HTML Converter

A dependency-free Markdown to HTML converter written in Python. It reads
Markdown from standard input and writes HTML to standard output.

## Usage

```bash
python3 md2html.py < document.md > document.html
```

or interactively:

```bash
python3 md2html.py
```

## Supported syntax

- ATX headings (`#` through `######`)
- Paragraphs and hard line breaks
- Bold, italic, bold+italic, and strikethrough
- Inline code and fenced/indented code blocks
- Links and images (with optional titles)
- Unordered, ordered, and nested lists
- Blockquotes
- Horizontal rules
- GitHub-style tables with alignment
- HTML escaping for generated output

## Tests

Run the unit test suite with the standard library `unittest` module:

```bash
python3 -m unittest -v
```
