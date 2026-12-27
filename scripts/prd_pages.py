"""Find the page of each heading in a rendered PRD PDF (helper for scripts/build_prd.mjs).

Usage: python prd_pages.py PDF HEADINGS.json  -> prints a JSON list of 1-based page numbers.
Needs pypdf (uv run --with pypdf) or PyMuPDF. Not part of the app or the release path.
"""

from __future__ import annotations

import json
import re
import sys


def page_texts(path: str) -> list[str]:
    try:
        from pypdf import PdfReader

        return [(p.extract_text() or "") for p in PdfReader(path).pages]
    except ImportError:
        import fitz  # PyMuPDF

        with fitz.open(path) as doc:
            return [p.get_text() for p in doc]


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def main() -> None:
    pdf, heads_path = sys.argv[1], sys.argv[2]
    heads = json.load(open(heads_path, encoding="utf-8"))
    pages = [norm(t) for t in page_texts(pdf)]
    start = 0
    for i, t in enumerate(pages):
        if "endoftoc" in t:
            start = i + 1
            break
    out, cur = [], start
    for h in heads:
        key = norm(h)[:40]
        found = None
        for i in range(cur, len(pages)):
            if key in pages[i]:
                found = i
                break
        if found is None:
            out.append(None)
        else:
            out.append(found + 1)
            cur = found
    print(json.dumps(out))


if __name__ == "__main__":
    main()
