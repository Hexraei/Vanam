"""The release scripts used by CI (scripts/check_bundle.py, scripts/check_dist.py)."""
from __future__ import annotations

import importlib.util
import tarfile
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_bundle_missing_index_is_a_problem(tmp_path):
    assert "index.html is missing" in load("check_bundle").problems(tmp_path)[0]


def test_bundle_with_figma_or_external_assets_is_refused(tmp_path):
    mod = load("check_bundle")
    (tmp_path / "index.html").write_text('<script src="/assets/a.js"></script>')
    (tmp_path / "a.js").write_text("fetch('/api/x')")
    assert mod.problems(tmp_path) == []
    (tmp_path / "b.css").write_text("a{background:url(https://cdn.example.com/x.png)}")
    (tmp_path / "c.svg").write_text("<svg><!-- from https://www.figma.com/file/abc --></svg>")
    found = mod.problems(tmp_path)
    assert any("b.css" in p and "external" in p for p in found)
    assert any("c.svg" in p and "figma.com" in p for p in found)


def _build(dist: Path, wheel_files: dict[str, str], sdist_files: dict[str, str]):
    dist.mkdir()
    with zipfile.ZipFile(dist / "vanam-0-py3-none-any.whl", "w") as z:
        for n, t in wheel_files.items():
            z.writestr(n, t)
    src = dist / "src"
    with tarfile.open(dist / "vanam-0.tar.gz", "w:gz") as t:
        for n, text in sdist_files.items():
            f = src / "f"
            src.mkdir(exist_ok=True)
            f.write_text(text)
            t.add(f, arcname=n)


GOOD = {"vanam/web/static/index.html": "<html></html>", "vanam/cli.py": "x = 1"}
SGOOD = {"vanam-0/src/vanam/web/static/index.html": "<html></html>"}


def test_dist_with_the_bundle_passes(tmp_path):
    _build(tmp_path / "d", GOOD, SGOOD)
    assert load("check_dist").problems(tmp_path / "d") == []


def test_dist_without_bundle_or_with_frontend_or_external_url_fails(tmp_path):
    mod = load("check_dist")
    _build(tmp_path / "a", {"vanam/cli.py": "x"}, SGOOD)
    assert any("web bundle" in p for p in mod.problems(tmp_path / "a"))
    _build(tmp_path / "b", {**GOOD, "vanam/web/static/m.js": "//figma.com"},
           {**SGOOD, "vanam-0/frontend/src/a.ts": "x"})
    found = mod.problems(tmp_path / "b")
    assert any("frontend/" in p for p in found) and any("figma.com" in p for p in found)
    _build(tmp_path / "c", {**GOOD, "vanam/web/static/i.html": '<img src="http://x.test/a.png">'},
           SGOOD)
    assert any("external" in p for p in mod.problems(tmp_path / "c"))
