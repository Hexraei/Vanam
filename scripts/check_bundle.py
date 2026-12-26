"""Release check: fail when the built web bundle is missing or unfit (run before `uv build`).

The bundle is the output of `npm run build` in web/, in src/vanam/web/static. It must have an
index.html, and its text files must not point at figma.com or at an external http(s) asset
(the app's CSP is default-src 'self').
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "src" / "vanam" / "web" / "static"
TEXT = {".html", ".js", ".css", ".svg", ".json", ".map", ".txt", ".webmanifest"}
EXTERNAL = re.compile(rb"""(?:src|href)\s*=\s*["']https?://|url\(\s*["']?https?://|@import\s+["']?https?://""",
                      re.I)


def problems(static: Path) -> list[str]:
    index = static / "index.html"
    if not index.is_file():
        return [f"{index} is missing. Run 'npm ci && npm run build' in web/ first."]
    found = []
    for path in sorted(p for p in static.rglob("*") if p.is_file() and p.suffix in TEXT):
        data = path.read_bytes()
        rel = path.relative_to(static).as_posix()
        if b"figma.com" in data.lower():
            found.append(f"{rel} mentions figma.com")
        if EXTERNAL.search(data):
            found.append(f"{rel} loads an external http(s) asset")
    return found


def main(argv: list[str]) -> int:
    static = Path(argv[1]) if len(argv) > 1 else STATIC
    found = problems(static)
    for p in found:
        print(f"ERROR: {p}", file=sys.stderr)
    if not found:
        print(f"ok: {static / 'index.html'}")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
