"""The web app recognises some server sentences by their first words; they must still exist."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_every_sentence_the_web_app_knows_is_still_in_the_server():
    known = json.loads((ROOT / "web/src/api/server-text.json").read_text(encoding="utf-8"))
    source = "\n".join(p.read_text(encoding="utf-8")
                       for p in sorted((ROOT / "src/vanam").rglob("*.py")))
    assert known
    assert [text for text in known if text not in source] == []
