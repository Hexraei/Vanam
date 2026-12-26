"""Release check after `uv build`: the packages hold the web bundle and nothing they should not.

Usage: python scripts/check_dist.py [dist folder]
"""

from __future__ import annotations

import re
import sys
import tarfile
import zipfile
from pathlib import Path

MAX_SDIST_BYTES = 5 * 1024 * 1024
FORBIDDEN = ("node_modules/", "frontend/", "e2e/screenshots/", "test-results/",
             "playwright-report/", ".superpowers/", ".claude/", ".sqlite")
INDEX = "vanam/web/static/index.html"
STATIC = "vanam/web/static/"
TEXT = (".html", ".js", ".css", ".svg", ".json", ".map")
EXTERNAL = re.compile(rb"""(?:src|href)\s*=\s*["']https?://|url\(\s*["']?https?://|@import\s+["']?https?://""",
                      re.I)


def _static_members(path: Path) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as whl:
            for n in whl.namelist():
                if STATIC in n and n.endswith(TEXT):
                    out[n] = whl.read(n)
    else:
        with tarfile.open(path) as tar:
            for m in tar.getmembers():
                if STATIC in m.name and m.isfile() and m.name.endswith(TEXT):
                    f = tar.extractfile(m)
                    if f is not None:
                        out[m.name] = f.read()
    return out


def problems(dist: Path) -> list[str]:
    sdists, wheels = sorted(dist.glob("*.tar.gz")), sorted(dist.glob("*.whl"))
    if len(sdists) != 1 or len(wheels) != 1:
        return [f"expected one sdist and one wheel in {dist}, found {len(sdists)} and "
                f"{len(wheels)}; empty the folder and run 'uv build' again"]
    found = []
    with tarfile.open(sdists[0]) as tar:
        names = {sdists[0]: tar.getnames()}
    with zipfile.ZipFile(wheels[0]) as whl:
        names[wheels[0]] = whl.namelist()
    for path, members in names.items():
        size = path.stat().st_size
        print(f"{path.name}: {size} bytes, {len(members)} files")
        if not any(m.endswith(INDEX) for m in members):
            found.append(f"{path.name} does not contain the web bundle ({INDEX})")
        found += [f"{path.name} contains {m}" for m in members
                  if any(f in m for f in FORBIDDEN)][:5]
        for name, data in _static_members(path).items():
            if b"figma.com" in data.lower():
                found.append(f"{path.name}: {name} mentions figma.com")
            if EXTERNAL.search(data):
                found.append(f"{path.name}: {name} loads an external http(s) asset")
    if sdists[0].stat().st_size > MAX_SDIST_BYTES:
        found.append(f"{sdists[0].name} is larger than {MAX_SDIST_BYTES} bytes")
    return found


def main(argv: list[str]) -> int:
    dist = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent / "dist"
    found = problems(dist)
    for p in found:
        print(f"ERROR: {p}", file=sys.stderr)
    if not found:
        print("ok")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
