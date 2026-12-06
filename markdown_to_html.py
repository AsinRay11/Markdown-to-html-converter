#!/usr/bin/env python3
"""Compatibility wrapper around :mod:`md2html`."""

from md2html import convert, main

markdown_to_html = convert


if __name__ == "__main__":
    raise SystemExit(main())
