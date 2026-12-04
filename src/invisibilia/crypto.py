"""Encryption at rest and password hashing.

Personal data (profiles, message bodies, mail credentials) is encrypted with a
key that lives *outside* the database: either the INVISIBILIA_SECRET_KEY
environment variable or a 0600 key file in the data directory. A copy of the
database on its own is therefore unreadable. Anyone who has both the database
and the key can read everything, so protect the data directory.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import LargeBinary
from sqlalchemy.types import TypeDecorator


class Cipher:
    def __init__(self, master: bytes):
        self._master = master
        self._fernet = Fernet(self._derive(b"invisibilia/data/v1"))

    def _derive(self, info: bytes) -> bytes:
        raw = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(self._master)
        return base64.urlsafe_b64encode(raw)

    def session_secret(self) -> str:
        return self._derive(b"invisibilia/session/v1").decode()

    def encrypt(self, data: bytes) -> bytes:
        return self._fernet.encrypt(data)

    def decrypt(self, token: bytes) -> bytes:
        try:
            return self._fernet.decrypt(token)
        except InvalidToken as exc:
            raise ValueError(
                "Could not decrypt stored data: the secret key does not match this database."
            ) from exc


_cipher: Cipher | None = None


def load_master_key(key_path: Path, env_secret: str | None) -> bytes:
    """Return the master key, creating the key file on first run."""
    if env_secret:
        return hashlib.sha256(env_secret.encode()).digest()
    if key_path.exists():
        return base64.urlsafe_b64decode(key_path.read_text().strip())
    key = secrets.token_bytes(32)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(base64.urlsafe_b64encode(key).decode())
    return key


def init_cipher(master: bytes) -> Cipher:
    global _cipher
    _cipher = Cipher(master)
    return _cipher


def cipher() -> Cipher:
    if _cipher is None:
        raise RuntimeError("Cipher not initialised; call init_cipher() first.")
    return _cipher


class EncryptedText(TypeDecorator):
    """A text column stored encrypted."""

    impl = LargeBinary
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect: Any) -> bytes | None:
        if value is None:
            return None
        return cipher().encrypt(value.encode())

    def process_result_value(self, value: bytes | None, dialect: Any) -> str | None:
        if value is None:
            return None
        return cipher().decrypt(value).decode()


class EncryptedJSON(TypeDecorator):
    """A JSON document stored encrypted."""

    impl = LargeBinary
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> bytes | None:
        if value is None:
            return None
        return cipher().encrypt(json.dumps(value, separators=(",", ":")).encode())

    def process_result_value(self, value: bytes | None, dialect: Any) -> Any:
        if value is None:
            return None
        return json.loads(cipher().decrypt(value))


# -- passwords ---------------------------------------------------------------

_SCRYPT = {"n": 2**15, "r": 8, "p": 1}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, maxmem=2**27, **_SCRYPT)
    return "scrypt${n}${r}${p}${salt}${digest}".format(
        **_SCRYPT, salt=salt.hex(), digest=digest.hex()
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        candidate = hashlib.scrypt(
            password.encode(),
            salt=bytes.fromhex(salt),
            dklen=32,
            maxmem=2**27,
            n=int(n),
            r=int(r),
            p=int(p),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate.hex(), digest)
