"""Signatures for licence keys, ported from Vigildex's core/crypto.py (PqSigPublicKey, PqSigPrivateKey).

A signature has two halves, ML-DSA-87 (post-quantum) and Ed25519, and both must verify. Each signature names its
purpose, so a signature made for one thing can never be replayed as another:

    context = "dossra/" + purpose + "/v1";  message = context || 0x00 || payload

The private key is two 32-byte seeds. It is only ever used on Mike's offline issuing machine
(tools/licensing/dossra_licence.py), sealed in a file with a passphrase (``seal_with_passphrase``). The server only
holds public keys (``data/licence_trust.json``).
"""

from __future__ import annotations

import base64
import hashlib
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric import ed25519, mldsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ALG = "mldsa87+ed25519"
PURPOSES = frozenset({"licence"})
_MLDSA87_SIG_SIZE = 4627
_ED25519_SIG_SIZE = 64


def context(purpose: str) -> bytes:
    if purpose not in PURPOSES:
        raise ValueError(f"unknown signature purpose {purpose!r}")
    return f"dossra/{purpose}/v1".encode()


def _message(purpose: str, payload: bytes) -> bytes:
    return context(purpose) + b"\x00" + payload


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _unb64(s: object) -> bytes:
    if not isinstance(s, str):
        raise ValueError("not a base64 string")  # noqa: TRY004 - callers handle one error type
    raw = base64.b64decode(s, validate=True)
    if base64.b64encode(raw).decode() != s:  # one signature has one spelling
        raise ValueError("non-canonical base64")
    return raw


class PublicKey:
    """Hybrid public key. ``kid`` = hex of the first 16 bytes of SHA-384(u16be(len(mldsa)) || mldsa || ed25519)."""

    def __init__(self, mldsa_raw: bytes, ed_raw: bytes) -> None:
        if len(ed_raw) != 32:
            raise ValueError("bad Ed25519 public key")
        self._m = mldsa.MLDSA87PublicKey.from_public_bytes(mldsa_raw)
        self._e = ed25519.Ed25519PublicKey.from_public_bytes(ed_raw)
        self.mldsa_raw, self.ed_raw = bytes(mldsa_raw), bytes(ed_raw)
        self._digest = hashlib.sha384(len(mldsa_raw).to_bytes(2, "big") + mldsa_raw + ed_raw).digest()

    @property
    def kid(self) -> str:
        return self._digest[:16].hex()

    def wire(self) -> dict[str, str]:
        return {"kid": self.kid, "mldsa87": _b64(self.mldsa_raw), "ed25519": _b64(self.ed_raw)}

    @classmethod
    def from_wire(cls, d: object) -> PublicKey:
        """Parse ``{"kid","mldsa87","ed25519"}``; a given kid must match the key. Raises ValueError."""
        if not isinstance(d, dict):
            raise ValueError("public key must be an object")  # noqa: TRY004
        try:
            key = cls(_unb64(d.get("mldsa87")), _unb64(d.get("ed25519")))
        except Exception as exc:
            raise ValueError("bad public key encoding") from exc
        if d.get("kid") and d["kid"] != key.kid:
            raise ValueError("kid does not match the key")
        return key

    def verify(self, purpose: str, payload: bytes, sig: object) -> bool:
        """True only if alg and kid match and both halves verify."""
        if purpose not in PURPOSES or not isinstance(sig, dict):
            return False
        if sig.get("alg") != ALG or sig.get("kid") != self.kid:
            return False
        try:
            ms, es = _unb64(sig.get("mldsa87")), _unb64(sig.get("ed25519"))
        except ValueError:
            return False
        if len(ms) != _MLDSA87_SIG_SIZE or len(es) != _ED25519_SIG_SIZE:
            return False
        msg = _message(purpose, payload)
        ok_m = ok_e = True
        try:
            self._m.verify(ms, msg, context(purpose))
        except Exception:  # noqa: BLE001 - InvalidSignature; check both halves before deciding
            ok_m = False
        try:
            self._e.verify(es, msg)
        except Exception:  # noqa: BLE001
            ok_e = False
        return ok_m and ok_e


class PrivateKey:
    """Hybrid private key (ML-DSA-87 + Ed25519). Only for the offline issuing tool."""

    def __init__(self, mldsa_seed: bytes, ed_seed: bytes) -> None:
        if len(mldsa_seed) != 32 or len(ed_seed) != 32:
            raise ValueError("bad seed length")
        self._m = mldsa.MLDSA87PrivateKey.from_seed_bytes(mldsa_seed)
        self._e = ed25519.Ed25519PrivateKey.from_private_bytes(ed_seed)
        self._seeds = (bytes(mldsa_seed), bytes(ed_seed))
        self._pub = PublicKey(self._m.public_key().public_bytes_raw(), self._e.public_key().public_bytes_raw())

    @classmethod
    def generate(cls) -> PrivateKey:
        return cls(os.urandom(32), os.urandom(32))

    def seeds(self) -> bytes:
        """64 bytes: ML-DSA seed || Ed25519 seed. Seal with a passphrase before storing."""
        return self._seeds[0] + self._seeds[1]

    @classmethod
    def from_seeds(cls, both: bytes) -> PrivateKey:
        if len(both) != 64:
            raise ValueError("bad seed length")
        return cls(both[:32], both[32:])

    def public(self) -> PublicKey:
        return self._pub

    def sign(self, purpose: str, payload: bytes) -> dict[str, str]:
        msg = _message(purpose, payload)
        return {"alg": ALG, "kid": self._pub.kid, "mldsa87": _b64(self._m.sign(msg, context(purpose))),
                "ed25519": _b64(self._e.sign(msg))}


# --- the issuing key file: Argon2id -> AES-256-GCM, as Vigildex's seal_with_passphrase --------------------------------

class WrongPassphrase(Exception):
    pass


_PP_MAGIC = b"DXPP1"
_PP_PARAMS = {"time_cost": 4, "memory_cost": 256 * 1024, "parallelism": 2}  # 256 MiB: offline key files only


def seal_with_passphrase(plaintext: bytes, passphrase: str, aad: bytes) -> bytes:
    """``DXPP1 || salt(16) || nonce(12) || ciphertext+tag``."""
    if len(passphrase) < 16:
        raise ValueError("the passphrase needs at least 16 characters")
    salt, nonce = os.urandom(16), os.urandom(12)
    return _PP_MAGIC + salt + nonce + AESGCM(_argon2(passphrase, salt)).encrypt(nonce, plaintext, _PP_MAGIC + aad)


def open_with_passphrase(blob: bytes, passphrase: str, aad: bytes) -> bytes:
    if not blob.startswith(_PP_MAGIC) or len(blob) < len(_PP_MAGIC) + 28 + 16:
        raise WrongPassphrase
    salt, nonce, ct = blob[5:21], blob[21:33], blob[33:]
    try:
        return AESGCM(_argon2(passphrase, salt)).decrypt(nonce, ct, _PP_MAGIC + aad)
    except InvalidTag:
        raise WrongPassphrase from None


def _argon2(passphrase: str, salt: bytes) -> bytes:
    from argon2.low_level import Type, hash_secret_raw

    return hash_secret_raw(passphrase.encode(), salt, hash_len=32, type=Type.ID, **_PP_PARAMS)
