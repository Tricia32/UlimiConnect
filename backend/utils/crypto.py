"""AES-256-GCM encryption for facial biometric embeddings.

Embeds a 512-dim float vector into encrypted JSON stored in Farmer.face_template.
Uses HKDF-SHA256 to derive a 256-bit key from Django SECRET_KEY + a fixed salt.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import struct
from typing import Any

from django.conf import settings


def _derive_key() -> bytes:
    """HKDF-SHA256: derive a 32-byte AES key from SECRET_KEY."""
    secret = (getattr(settings, "SECRET_KEY", "") or "ulimiconnect-fallback").encode("utf-8")
    salt = b"ulimiconnect_facial_biometric_kdf"
    prk = hmac.new(salt, secret, hashlib.sha256).digest()
    return hmac.new(prk, b"aes-key", hashlib.sha256).digest()  # 32 bytes


_AES_KEY = _derive_key()


def encrypt_embedding(embedding: list[float]) -> str:
    """Encrypt a 512-dim embedding (list of floats) to a hex string.

    Returns a JSON-serialisable hex string containing the nonce (12 bytes) +
    ciphertext + auth tag.
    """
    if len(embedding) != 512:
        raise ValueError(f"Embedding must be 512 dimensions, got {len(embedding)}")

    raw = struct.pack(f"<{len(embedding)}f", *embedding)
    nonce = os.urandom(12)

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    aesgcm = AESGCM(_AES_KEY)
    ciphertext = aesgcm.encrypt(nonce, raw, None)
    return (nonce + ciphertext).hex()


def decrypt_embedding(encrypted_hex: str) -> list[float]:
    """Decrypt a hex string back to a 512-dim embedding."""
    raw = bytes.fromhex(encrypted_hex)
    nonce, ciphertext = raw[:12], raw[12:]

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    aesgcm = AESGCM(_AES_KEY)
    plaintext = aesgcm.decrypt(nonce, ciphertext, None)
    count = len(plaintext) // 4
    return list(struct.unpack(f"<{count}f", plaintext))


def embedding_to_storage(embedding: list[float]) -> dict[str, Any]:
    """Convert a raw 512d embedding to the storable dict format."""
    encrypted = encrypt_embedding(embedding)
    return {
        "v": 1,
        "algo": "mobilefacenet",
        "dims": 512,
        "payload": encrypted,
    }


def embedding_from_storage(stored: dict[str, Any]) -> list[float] | None:
    """Recover a 512d embedding from the storable dict format."""
    if not isinstance(stored, dict):
        return None
    payload = stored.get("payload")
    if not payload:
        return None
    try:
        return decrypt_embedding(payload)
    except Exception:
        return None
