"""Prints a PDF's text, for reading an issuer's terms.

Usage: uv run --no-project --with pypdf python -X utf8 scripts/pdftext.py FILE.pdf
"""
import sys

from pypdf import PdfReader

for i, page in enumerate(PdfReader(sys.argv[1]).pages, 1):
    print(f"--- page {i}\n{page.extract_text() or ''}")
