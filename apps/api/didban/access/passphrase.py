"""Passphrase hashing with the standard-library scrypt KDF.

Stored format: ``scrypt$<n>$<r>$<p>$<salt-b64>$<hash-b64>``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from typing import Final

MIN_LENGTH: Final = 12
MAX_LENGTH: Final = 256

_N: Final = 2**15
_R: Final = 8
_P: Final = 1
_DKLEN: Final = 32
_SALT_BYTES: Final = 16
_MAXMEM: Final = 64 * 1024 * 1024
_PARTS: Final = 6


class WeakPassphraseError(ValueError):
    pass


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _derive(passphrase: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        passphrase.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=_MAXMEM, dklen=_DKLEN
    )


def validate(passphrase: str) -> None:
    if not MIN_LENGTH <= len(passphrase) <= MAX_LENGTH:
        raise WeakPassphraseError(f"passphrase must be {MIN_LENGTH} to {MAX_LENGTH} characters")
    if not passphrase.strip():
        raise WeakPassphraseError("passphrase must not be blank")


def hash_passphrase(passphrase: str) -> str:
    validate(passphrase)
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = _derive(passphrase, salt, _N, _R, _P)
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(digest)}"


def verify_passphrase(passphrase: str, stored: str) -> bool:
    parts = stored.split("$")
    if len(parts) != _PARTS or parts[0] != "scrypt" or len(passphrase) > MAX_LENGTH:
        return False
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt, expected = _unb64(parts[4]), _unb64(parts[5])
        actual = _derive(passphrase, salt, n, r, p)
    except (ValueError, MemoryError):
        return False
    return hmac.compare_digest(actual, expected)


# Verified against unknown accounts so their response time matches a real check.
DUMMY_HASH: Final = f"scrypt${_N}${_R}${_P}${_b64(b'0' * _SALT_BYTES)}${_b64(b'0' * _DKLEN)}"
