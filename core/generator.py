"""
Generador de contraseñas seguras basado en `secrets` (CSPRNG).
"""

import math
import secrets
import string
from dataclasses import dataclass

SYMBOLS = "!@#$%^&*_-+=?/.()[]{}:;~"
AMBIGUOUS = "Il1O0o|`'\";,."


class GeneratorError(ValueError):
    """Error del generador que transporta una clave i18n y sus parámetros.

    La UI traduce con `i18n.t(exc.message_key, **exc.params)`; el core no
    depende de la internacionalización, solo devuelve la clave.
    """

    def __init__(self, message_key: str, **params):
        super().__init__(message_key)
        self.message_key = message_key
        self.params = params


@dataclass
class GeneratorOptions:
    """Criterios del generador de contraseñas."""

    length: int = 20
    uppercase: bool = True
    lowercase: bool = True
    digits: bool = True
    symbols: bool = True
    avoid_ambiguous: bool = True
    require_every_set: bool = True


def generate(options: GeneratorOptions) -> str:
    """Genera una contraseña según los criterios dados.

    Lanza ValueError si no hay ningún conjunto de caracteres disponible.
    """
    sets: list[str] = []
    if options.uppercase:
        sets.append(string.ascii_uppercase)
    if options.lowercase:
        sets.append(string.ascii_lowercase)
    if options.digits:
        sets.append(string.digits)
    if options.symbols:
        sets.append(SYMBOLS)

    if options.avoid_ambiguous:
        sets = ["".join(c for c in s if c not in AMBIGUOUS) for s in sets]
        sets = [s for s in sets if s]

    if not sets:
        raise GeneratorError("errors.gen.no_sets")

    if options.require_every_set:
        # Garantiza al menos un carácter de cada conjunto elegido.
        chars = [secrets.choice(s) for s in sets]
        pool = "".join(sets)
    else:
        chars = []
        pool = "".join(sets)

    if options.length < len(chars):
        raise GeneratorError("errors.gen.min_length", min=len(chars))

    while len(chars) < options.length:
        chars.append(secrets.choice(pool))

    # Mezcla criptográficamente para no revelar la posición fija.
    for i in range(len(chars) - 1, 0, -1):
        j = secrets.randbelow(i + 1)
        chars[i], chars[j] = chars[j], chars[i]

    return "".join(chars)


def strength_label(password: str) -> str:
    """Devuelve la clave i18n de la fuerza (p. ej. 'strength.weak').

    Basada en entropía aproximada. La UI (y la API local) traducen el
    resultado con `i18n.t()`, de modo que el valor expuesto es estable y
    no depende del idioma activo.
    """
    if not password:
        return "strength.none"
    pool = 0
    if any(c.islower() for c in password):
        pool += 26
    if any(c.isupper() for c in password):
        pool += 26
    if any(c.isdigit() for c in password):
        pool += 10
    if any(c in SYMBOLS for c in password):
        pool += len(SYMBOLS)
    entropy = len(password) * (math.log2(pool) if pool > 1 else 0)
    if entropy < 40:
        return "strength.weak"
    if entropy < 60:
        return "strength.medium"
    if entropy < 80:
        return "strength.good"
    return "strength.excellent"