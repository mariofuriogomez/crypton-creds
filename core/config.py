"""
Configuración persistente de Crypton Creds.

Guarda datos no sensibles entre sesiones (por ahora, la ruta de la última
base de datos usada) en un JSON bajo $XDG_CONFIG_HOME/crypton-creds/.
Si el directorio de configuración no se puede escribir, se usa un fallback
en el directorio home. Nunca lanza excepciones hacia el llamante: una
configuración ilegible debe degradar al comportamiento por defecto.
"""

import json
import os
from pathlib import Path
from typing import Optional

APP_NAME = "crypton-creds"
CONFIG_FILENAME = "config.json"
FALLBACK_FILENAME = ".cryptoncreds.json"


def _config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config"
    )
    return Path(base) / APP_NAME / CONFIG_FILENAME


def _fallback_path() -> Path:
    return Path.home() / FALLBACK_FILENAME


def _read_json(path: Path) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_config() -> dict:
    """Lee la configuración (config XDG primero; fallback home si no existe)."""
    data = _read_json(_config_path())
    if data:
        return data
    return _read_json(_fallback_path())


def save_config(config: dict) -> None:
    """Escribe la configuración; si falla, intenta el fallback en home."""
    try:
        path = _config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(config, fh, ensure_ascii=False, indent=2)
        return
    except OSError:
        pass
    try:
        with open(_fallback_path(), "w", encoding="utf-8") as fh:
            json.dump(config, fh, ensure_ascii=False, indent=2)
    except OSError:
        pass  # si tampoco el fallback, se ignora silenciosamente


def get_last_db() -> Optional[str]:
    """Ruta de la última base de datos usada, o None si no se recuerda."""
    value = load_config().get("last_db")
    return value if isinstance(value, str) and value else None


def set_last_db(path: str) -> None:
    """Recuerda la ruta de la base de datos usada en esta sesión."""
    config = load_config()
    config["last_db"] = path
    save_config(config)


# ----- Preferencias ajustables desde el diálogo Preferencias -------------
# `0` en los timeouts significa "desactivado".

DEFAULT_SETTINGS: dict = {
    "lock_timeout_minutes": 5,      # 0 desactiva el bloqueo por inactividad
    "clipboard_clear_seconds": 30,  # 0 desactiva la limpieza del portapapeles
    "gen_length": 20,
    "gen_uppercase": True,
    "gen_lowercase": True,
    "gen_digits": True,
    "gen_symbols": True,
    "gen_avoid_ambiguous": True,
    "gen_require_every_set": True,
    "api_autostart": False,         # arrancar con la API local activa
    "language": "es",               # idioma de la interfaz (ver i18n)
}


def get_setting(key: str):
    """Lee una preferencia con el tipo de su valor por defecto.

    Si falta en el archivo o tiene un tipo inválido, devuelve el defecto.
    """
    fallback = DEFAULT_SETTINGS.get(key)
    if fallback is None:
        return load_config().get(key)
    value = load_config().get(key, fallback)
    if isinstance(fallback, bool):
        return value if isinstance(value, bool) else fallback
    if isinstance(fallback, int):
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        return fallback
    return value


def set_setting(key: str, value) -> None:
    """Guarda una única preferencia."""
    config = load_config()
    config[key] = value
    save_config(config)


def set_settings(values: dict) -> None:
    """Guarda varias preferencias de una sola escritura."""
    config = load_config()
    config.update(values)
    save_config(config)