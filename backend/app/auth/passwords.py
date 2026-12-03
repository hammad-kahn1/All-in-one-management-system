"""Argon2id password hashing and verification."""

import asyncio
import secrets

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

PASSWORD_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65_536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)
_HASH_SLOTS = asyncio.Semaphore(2)
DUMMY_PASSWORD_HASH = PASSWORD_HASHER.hash(secrets.token_urlsafe(32))


async def hash_password(password: str) -> str:
    """Hash off the event loop because Argon2 intentionally consumes CPU and memory."""
    async with _HASH_SLOTS:
        return await asyncio.to_thread(PASSWORD_HASHER.hash, password)


async def verify_password(password: str, password_hash: str) -> bool:
    try:
        async with _HASH_SLOTS:
            return await asyncio.to_thread(PASSWORD_HASHER.verify, password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


async def password_hash_needs_rehash(password_hash: str) -> bool:
    try:
        async with _HASH_SLOTS:
            return await asyncio.to_thread(PASSWORD_HASHER.check_needs_rehash, password_hash)
    except (VerificationError, InvalidHashError):
        return True
