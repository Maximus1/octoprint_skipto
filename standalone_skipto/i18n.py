"""Internationalisierungsmanager fuer das SkipTo-Tool.

Laedt JSON- Dictionaries pro Sprache und stellt die ``tr()``-Funktion zum
Look-up in UI-Texten und Tooltips bereit.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict

_LANG_DIR: Path = Path(__file__).resolve().parent / "i18n"
_FALLBACK_LANG: str = "en"

# Globale Instanz (Singleton-Zugriff ueber get_translations / set_language)
_current_lang: str = _FALLBACK_LANG
_translations: Dict[str, Dict[str, str]] = {}


def _load_translations(lang: str) -> Dict[str, str]:
    """Laedt die JSON-Datei fuer *lang* und gibt sie als Dictionary zurueck."""
    if lang in _translations:
        return _translations[lang]
    path: Path = _LANG_DIR / f"{lang}.json"
    if not path.exists():
        path = _LANG_DIR / f"{_FALLBACK_LANG}.json"
    with open(path, "r", encoding="utf-8") as fh:
        data: Dict[str, str] = json.load(fh)
    _translations[lang] = data
    return data


def set_language(lang: str) -> None:
    """Setzt die aktive Sprache fuer alle ``tr()``-Aufrufe."""
    global _current_lang
    _current_lang = lang
    # Preload sofort, damit fehlende Dateien frueh erkannt werden
    _load_translations(lang)


def get_language() -> str:
    """Gibt die aktuell aktive Sprache zurueck."""
    return _current_lang


def tr(key: str) -> str:
    """Uebersetzt *key* in die aktuelle Sprache.

    Faelt zunaechst zurueck auf die Standardsprache (EN), dann auf den
    rohen Schluessel selbst.
    """
    # Aktuelle Sprache
    table = _translations.get(_current_lang) or _load_translations(_current_lang)
    if key in table:
        return table[key]
    # Fallback EN
    if _current_lang != _FALLBACK_LANG:
        en_table = _load_translations(_FALLBACK_LANG)
        if key in en_table:
            return en_table[key]
    # Letzter Ausweg: Schluessel zurueckgeben
    return key


def available_languages() -> list[str]:
    """Gibt die verfuegbaren Sprachcodes sortiert zurueck."""
    langs: list[str] = []
    for entry in os.listdir(_LANG_DIR):
        if entry.endswith(".json"):
            langs.append(entry[:-5])
    return sorted(langs)


# Beim Import automatisch auf System-Sprache oder EN initialisieren
_default_lang: str = _FALLBACK_LANG
import locale as _locale  # noqa: E402  (lokal, um Zirkelimport zu vermeiden)

try:
    _loc: str = _locale.getdefaultlocale()[0] or ""
    if _loc.startswith("de"):
        _default_lang = "de"
    elif _loc.startswith("en"):
        _default_lang = "en"
except Exception:  # noqa: BLE001  (breiter Fallback fuer edge-case locales)
    pass

set_language(_default_lang)
