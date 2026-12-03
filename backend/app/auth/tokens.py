"""Cryptographic token generation and one-way token hashing."""

import hashlib
import secrets


def create_opaque_token() -> str:
    """Return a high-entropy URL-safe bearer secret for one-time or refresh use."""
    return secrets.token_urlsafe(48)


def hash_token(raw_token: str) -> str:
    """Return a fixed-size SHA-256 digest suitable for indexed storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
