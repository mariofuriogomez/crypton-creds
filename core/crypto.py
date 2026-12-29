"""
Capa criptográfica de Crypton Creds.

- Derivación de clave con PBKDF2-HMAC-SHA256 (480.000 iteraciones).
- Cifrado simétrico con Fernet (AES-128-CBC + HMAC-SHA256), apoyado en la
  librería `cryptography`.
- Formato de archivo `.ccdb`: cabecera JSON + token Fernet.
"""

import base64
import json
import os

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

MAGIC = "CCDB1"
VERSION = 1
ITERATIONS = 480_000
SALT_BYTES = 16


class CryptoError(Exception):
    """Error genérico de la capa criptográfica."""


class WrongPasswordError(CryptoError):
    """La contraseña maestra es incorrecta."""


class VaultCorruptedError(CryptoError):
    """La base de datos está corrupta o no es válida."""


def derive_key(password: str, salt: bytes, iterations: int = ITERATIONS) -> bytes:
    """Deriva una clave Fernet a partir de la contraseña maestra."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=iterations,
    )
    return base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))


def encrypt_blob(blob: bytes, password: str, iterations: int = ITERATIONS) -> bytes:
    """Cifra un blob arbitrario y devuelve el contenido completo del archivo."""
    salt = os.urandom(SALT_BYTES)
    key = derive_key(password, salt, iterations)
    token = Fernet(key).encrypt(blob)
    header = {
        "magic": MAGIC,
        "version": VERSION,
        "iterations": iterations,
        "salt": base64.urlsafe_b64encode(salt).decode("ascii"),
    }
    return json.dumps(header).encode("ascii") + b"\n" + token


def decrypt_blob(file_bytes: bytes, password: str) -> bytes:
    """Descifra el contenido de un archivo `.ccdb`.

    Lanza WrongPasswordError si la contraseña es incorrecta y
    VaultCorruptedError si el formato no es reconocible.
    """
    header_line, sep, token = file_bytes.partition(b"\n")
    if not sep:
        raise VaultCorruptedError("El archivo no tiene el formato esperado.")
    try:
        header = json.loads(header_line.decode("ascii"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise VaultCorruptedError("Cabecera de base de datos inválida.") from exc

    if header.get("magic") != MAGIC:
        raise VaultCorruptedError("El archivo no es una base de datos de Crypton Creds.")

    try:
        salt = base64.urlsafe_b64decode(header["salt"].encode("ascii"))
        iterations = int(header["iterations"])
        key = derive_key(password, salt, iterations)
        return Fernet(key).decrypt(token)
    except InvalidToken as exc:
        raise WrongPasswordError("Contraseña maestra incorrecta.") from exc
    except (KeyError, ValueError) as exc:
        raise VaultCorruptedError("Parámetros de cifrado inválidos.") from exc