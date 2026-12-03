"""Cryptographic primitives used by the authentication service."""

import pytest

from app.auth.passwords import hash_password, verify_password
from app.auth.tokens import create_opaque_token, hash_token


def test_opaque_tokens_are_random_and_stored_as_one_way_hashes():
    first = create_opaque_token()
    second = create_opaque_token()

    assert first != second
    assert len(first) >= 60
    assert hash_token(first) != first
    assert len(hash_token(first)) == 64
    assert hash_token(first) != hash_token(second)


@pytest.mark.asyncio
async def test_passwords_use_argon2id_hashes_and_verify_without_plaintext_storage():
    password = "correct horse battery staple"
    stored_hash = await hash_password(password)

    assert stored_hash.startswith("$argon2id$")
    assert password not in stored_hash
    assert await verify_password(password, stored_hash)
    assert not await verify_password("incorrect password", stored_hash)


def test_access_jwt_has_no_client_supplied_tenant_authority():
    from uuid import uuid4

    from app.auth.jwt_tokens import create_access_token, decode_application_token

    user_id, session_id = uuid4(), uuid4()
    token, lifetime = create_access_token(user_id, session_id)
    claims = decode_application_token(token, "access")

    assert claims["sub"] == str(user_id)
    assert claims["sid"] == str(session_id)
    assert claims["typ"] == "access"
    assert "organization_id" not in claims
    assert "roles" not in claims
    assert 0 < lifetime <= 15 * 60
    with pytest.raises(ValueError):
        decode_application_token(token, "csrf")
