"""Secrets at rest (source passwords): AES-256-GCM with the source id as associated data, so a ciphertext copied to
another row does not decrypt (same rule as Vigildex's SecretBox). The key comes from DOSSRA_SECRET_KEY (base64, 32
bytes) or, when unset, from a key file created once in the data volume."""

from __future__ import annotations

import base64
import json
import os
from functools import lru_cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import get_settings

VERSION = b"\x01"


@lru_cache
def _key() -> bytes:
    env = os.environ.get("DOSSRA_SECRET_KEY")
    if env:
        k = base64.b64decode(env)
    else:
        path = get_settings().data_dir / "secret.key"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(base64.b64encode(AESGCM.generate_key(bit_length=256)))
        k = base64.b64decode(path.read_bytes())
    if len(k) != 32:
        raise ValueError("DOSSRA_SECRET_KEY must be 32 bytes, base64-encoded")
    return k


def seal(values: dict[str, str], aad: str) -> bytes:
    nonce = os.urandom(12)
    return VERSION + nonce + AESGCM(_key()).encrypt(nonce, json.dumps(values).encode(), aad.encode())


def open_sealed(blob: bytes | None, aad: str) -> dict[str, str]:
    if not blob:
        return {}
    if blob[:1] != VERSION:
        raise ValueError("unknown secret format")
    return json.loads(AESGCM(_key()).decrypt(blob[1:13], blob[13:], aad.encode()))
