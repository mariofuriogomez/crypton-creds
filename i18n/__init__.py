"""
Internacionalización (i18n) de Crypton Creds.

Las cadenas de la interfaz viven en `i18n/locales/<codigo>.json`. `t(clave,
**kwargs)` traduce una clave con interpolación opcional de {placeholders}.
Cascada de fallback: idioma activo -> español -> la propia clave. Nunca
lanza excepciones: una traducción ausente degrada a la clave para que la
interfaz siga siendo funcional.

El módulo no importa tkinter ni nada de la UI; `init()` lee el idioma
guardado en la configuración del usuario (`core.config`) y debe llamarse
una vez, antes de construir cualquier ventana.
"""

import json
from pathlib import Path
from typing import Any

LOCALES_DIR = Path(__file__).resolve().parent / "locales"
DEFAULT_LANGUAGE = "es"

#: Código de idioma -> nombre nativo (se muestra en Preferencias).
SUPPORTED_LANGUAGES: dict = {
    "es": "Español",
    "en": "English",
    "fr": "Français",
    "it": "Italiano",
    "de": "Deutsch",
}

_translations: dict = {}
_language: str = DEFAULT_LANGUAGE


def _load(code: str) -> dict:
    """Lee el JSON de un idioma; un archivo roto degrada a {}: fallback."""
    path = LOCALES_DIR / f"{code}.json"
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _table(code: str) -> dict:
    table = _translations.get(code)
    if table is None:
        table = _translations[code] = _load(code)
    return table


def init() -> None:
    """Activa el idioma guardado en la configuración del usuario."""
    from core import config  # import local: evita acoplar i18n al arranque

    saved = str(config.get_setting("language") or DEFAULT_LANGUAGE)
    set_language(saved)


def set_language(code: str) -> None:
    """Activa un idioma; un código desconocido degrada a español."""
    global _language
    _language = code if code in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE


def get_language() -> str:
    """Código del idioma activo (siempre uno de SUPPORTED_LANGUAGES)."""
    return _language


def language_name(code: str) -> str:
    """Nombre nativo de un idioma (p. ej. 'de' -> 'Deutsch')."""
    return SUPPORTED_LANGUAGES.get(code, code)


def t(key: str, **kwargs: Any) -> str:
    """Traduce `key` al idioma activo con interpolación {placeholder}.

    Si la clave falta en el idioma activo se intenta el español; si también
    falta, se devuelve la propia clave (la UI nunca se rompe por un vacío).
    """
    value = _table(_language).get(key)
    if value is None and _language != DEFAULT_LANGUAGE:
        value = _table(DEFAULT_LANGUAGE).get(key)
    if value is None:
        return key
    if kwargs:
        try:
            return value.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return value
    return value