"""口令散列与校验（PBKDF2-HMAC-SHA256 + 随机盐）。"""
from __future__ import annotations

import hashlib
import hmac
import secrets

_ITERATIONS = 120_000


def make_salt(nbytes: int = 16) -> str:
    return secrets.token_hex(nbytes)


def hash_password(password: str, salt: str) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), _ITERATIONS)
    return dk.hex()


def verify_password(password: str, salt: str, password_hash: str) -> bool:
    if not password_hash or not salt:
        return False
    return hmac.compare_digest(hash_password(password, salt), password_hash)
