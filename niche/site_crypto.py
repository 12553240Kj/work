"""Шифрование данных сайта паролем, совместимое с WebCrypto в браузере.

Ключ: PBKDF2-SHA256(пароль, соль, PBKDF2_ITERATIONS) → AES-256-GCM.
Данные перед шифрованием сжимаются gzip (в браузере их распаковывает DecompressionStream).
"""
from __future__ import annotations

import base64
import gzip
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

PBKDF2_ITERATIONS = 600_000
MIN_PASSWORD_LENGTH = 14
ENVELOPE_VERSION = 1


class WrongPassword(ValueError):
    pass


def _derive(password: str, salt: bytes, iterations: int) -> bytes:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iterations)
    return kdf.derive(password.encode("utf-8"))


def encrypt_for_browser(password: str, plaintext: bytes, *, iterations: int = PBKDF2_ITERATIONS) -> dict:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"password must have at least {MIN_PASSWORD_LENGTH} characters")
    salt, iv = os.urandom(16), os.urandom(12)
    ciphertext = AESGCM(_derive(password, salt, iterations)).encrypt(iv, gzip.compress(plaintext, mtime=0), None)
    return {
        "v": ENVELOPE_VERSION,
        "kdf": "PBKDF2-SHA256",
        "iter": iterations,
        "salt": base64.b64encode(salt).decode("ascii"),
        "iv": base64.b64encode(iv).decode("ascii"),
        "ct": base64.b64encode(ciphertext).decode("ascii"),
    }


def decrypt_from_browser(password: str, envelope: dict) -> bytes:
    if envelope.get("v") != ENVELOPE_VERSION or envelope.get("kdf") != "PBKDF2-SHA256":
        raise ValueError("unsupported envelope")
    salt = base64.b64decode(envelope["salt"])
    iv = base64.b64decode(envelope["iv"])
    ciphertext = base64.b64decode(envelope["ct"])
    try:
        compressed = AESGCM(_derive(password, salt, int(envelope["iter"]))).decrypt(iv, ciphertext, None)
    except InvalidTag as exc:
        raise WrongPassword("wrong password or corrupted data") from exc
    return gzip.decompress(compressed)
