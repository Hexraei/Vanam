"""UI message catalogs (spec section 2.2, M8).

en.json is the source catalog. ta.json exists so Tamil rendering can be switched on per
user, but its strings are English placeholders: Tamil text requires a verified source and
native human review before it may be shown (D-044). Missing keys always fall back to
English; a missing catalog falls back to en entirely.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

CATALOG_DIR = Path(__file__).parent / "i18n"
DEFAULT_LANG = "en"
LANG_COOKIE = "vanam_lang"


@lru_cache(maxsize=8)
def catalog(lang: str) -> dict[str, str]:
    en = _load(DEFAULT_LANG)
    if lang == DEFAULT_LANG:
        return en
    merged = dict(en)
    merged.update({k: v for k, v in _load(lang).items() if v})
    return merged


def _load(lang: str) -> dict[str, str]:
    path = CATALOG_DIR / f"{lang}.json"
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    data.pop("_meta", None)
    return data


def t(lang: str, key: str) -> str:
    return catalog(lang).get(key, key)


def lang_from_cookies(cookies: dict[str, str]) -> str:
    lang = cookies.get(LANG_COOKIE, DEFAULT_LANG)
    return lang if (CATALOG_DIR / f"{lang}.json").is_file() else DEFAULT_LANG
