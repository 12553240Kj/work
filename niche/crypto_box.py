"""Симметричное шифрование файлов, которыми обмениваются GitHub Actions и аналитик.

Ключ S выводится из секрета XMLRIVER_KEY через HMAC-SHA256, поэтому Actions может
получить его в любой момент, а сам секрет никуда не передаётся.

Формат файла: MAGIC | nonce (12 байт) | AES-256-GCM(gzip(данные)), MAGIC служит AAD.
"""
from __future__ import annotations

import gzip
import hashlib
import hmac
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"NCH1\n"
NONCE_SIZE = 12
TRANSPORT_LABEL = "niche-research/transport/v1"


class SealError(ValueError):
    """Файл не наш, повреждён или зашифрован другим ключом."""


def derive_key(secret: str, label: str = TRANSPORT_LABEL) -> bytes:
    if not secret:
        raise ValueError("secret must not be empty")
    return hmac.new(secret.encode("utf-8"), label.encode("utf-8"), hashlib.sha256).digest()


def is_sealed(blob: bytes) -> bool:
    return blob.startswith(MAGIC)


def seal(key: bytes, plaintext: bytes) -> bytes:
    _check_key(key)
    nonce = os.urandom(NONCE_SIZE)
    ciphertext = AESGCM(key).encrypt(nonce, gzip.compress(plaintext, mtime=0), MAGIC)
    return MAGIC + nonce + ciphertext


def open_sealed(key: bytes, blob: bytes) -> bytes:
    _check_key(key)
    if not is_sealed(blob):
        raise SealError("missing NCH1 header")
    body = blob[len(MAGIC):]
    if len(body) < NONCE_SIZE + 16:
        raise SealError("truncated file")
    nonce, ciphertext = body[:NONCE_SIZE], body[NONCE_SIZE:]
    try:
        compressed = AESGCM(key).decrypt(nonce, ciphertext, MAGIC)
    except InvalidTag as exc:
        raise SealError("wrong key or corrupted file") from exc
    return gzip.decompress(compressed)


def _check_key(key: bytes) -> None:
    if len(key) != 32:
        raise ValueError("key must be 32 bytes")
