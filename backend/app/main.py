"""FastAPI application entry point for the BizFlow API."""

from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from redis.asyncio import Redis

from app.api.auth import router as auth_router
from app.api.accounting import router as accounting_router
from app.api.crm import router as crm_router
from app.api.inventory import router as inventory_router
from app.api.hr import router as hr_router
from app.api.management import router as management_router
from app.api.organizations import router as organizations_router
from app.api.purchasing import router as purchasing_router
from app.api.sales import router as sales_router
from app.core.config import settings
from app.core.database import engine, get_session


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Open shared service clients and release their pools on shutdown."""
    app.state.redis = (
        Redis.from_url(settings.redis_url, decode_responses=True)
        if settings.redis_url
        else None
    )
    try:
        yield
    finally:
        if app.state.redis is not None:
            await app.state.redis.aclose()
        await engine.dispose()


app = FastAPI(
    title="BizFlow ERP API",
    description="Initial API foundation for BizFlow ERP.",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in settings.frontend_origins.split(",")
        if origin.strip()
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router)
app.include_router(organizations_router)
app.include_router(management_router)
app.include_router(crm_router)
app.include_router(inventory_router)
app.include_router(sales_router)
app.include_router(purchasing_router)
app.include_router(accounting_router)
app.include_router(hr_router)


@app.get("/api/v1/health", tags=["health"])
async def health_check() -> dict[str, str]:
    """Report that the API process is responding."""
    return {"status": "ok"}


@app.get("/api/v1/ready", tags=["health"])
async def readiness_check(
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    """Report readiness only when PostgreSQL accepts a query."""
    try:
        await session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is unavailable",
        ) from exc
    return {"status": "ready", "database": "available"}
