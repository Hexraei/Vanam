"""M8: UI message catalogs - English source, Tamil placeholder pending review (D-044)."""

import json

from vanam.web.i18n import CATALOG_DIR, catalog, lang_from_cookies, t


def test_english_catalog_has_no_empty_strings():
    assert catalog("en")
    assert all(v for v in catalog("en").values())


def test_tamil_catalog_is_explicitly_placeholder_and_falls_back_to_english():
    raw = json.loads((CATALOG_DIR / "ta.json").read_text(encoding="utf-8"))
    assert "review" in raw["_meta"]["status"].lower() or "placeholder" in \
        raw["_meta"]["status"].lower()
    # every ta key exists in en, and every en key is covered
    en = {k for k in json.loads((CATALOG_DIR / "en.json").read_text()) if k != "_meta"}
    ta = {k for k in raw if k != "_meta"}
    assert ta == en
    # ta values are English placeholders, never invented Tamil strings
    assert all(v.isascii() for v in catalog("ta").values())


def test_missing_language_falls_back_to_english():
    assert catalog("xx") == catalog("en")
    assert t("xx", "accept") == t("en", "accept")
    assert lang_from_cookies({"vanam_lang": "xx"}) == "en"
    assert lang_from_cookies({"vanam_lang": "ta"}) == "ta"
    assert lang_from_cookies({}) == "en"
