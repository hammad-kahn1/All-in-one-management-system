"""PostgreSQL-only fixtures isolated in uniquely named temporary schemas."""

import os
import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import settings, to_asyncpg_url
from app.db.base import Base
from app import models  # noqa: F401 - register mapped metadata


@pytest_asyncio.fixture
async def isolated_postgres_engine() -> AsyncIterator[tuple[AsyncEngine, str]]:
    """Create a disposable schema; tests never drop or rewrite user tables."""
    env_test_url = os.getenv("TEST_DATABASE_URL")
    database_url = to_asyncpg_url(env_test_url) if env_test_url else settings.async_test_database_url
    schema = f"bizflow_test_{uuid.uuid4().hex}"
    admin_engine: AsyncEngine | None = None
    test_engine: AsyncEngine | None = None

    try:
        admin_engine = create_async_engine(database_url, pool_pre_ping=True)
        async with admin_engine.connect() as connection:
            await connection.execute(text("SELECT version()"))
        async with admin_engine.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        await admin_engine.dispose()

        test_engine = create_async_engine(
            database_url,
            connect_args={"server_settings": {"search_path": schema}},
            pool_pre_ping=True,
        )
    except (ImportError, ModuleNotFoundError) as exc:
        if admin_engine is not None:
            await admin_engine.dispose()
        pytest.skip(f"PostgreSQL test dependencies are unavailable: {exc}")
    except SQLAlchemyError as exc:
        if admin_engine is not None:
            await admin_engine.dispose()
        pytest.skip(f"PostgreSQL is unavailable for integration tests: {exc.__class__.__name__}")
    except OSError as exc:
        if admin_engine is not None:
            await admin_engine.dispose()
        pytest.skip(f"PostgreSQL is unavailable for integration tests: {exc.__class__.__name__}")

    try:
        yield test_engine, schema
    finally:
        if test_engine is not None:
            await test_engine.dispose()
        if admin_engine is not None:
            try:
                async with admin_engine.begin() as connection:
                    await connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
            except SQLAlchemyError as exc:
                pytest.fail(
                    f"Could not remove isolated PostgreSQL test schema ({exc.__class__.__name__})."
                )
            await admin_engine.dispose()


@pytest_asyncio.fixture
async def postgres_engine(
    isolated_postgres_engine: tuple[AsyncEngine, str],
) -> AsyncIterator[AsyncEngine]:
    engine, _ = isolated_postgres_engine
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield engine

