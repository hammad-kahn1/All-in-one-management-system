"""Redis-backed authentication rate limiting with a development-only local fallback."""

import asyncio
import hashlib
import time

from fastapi import HTTPException, Request, status
from redis.exceptions import RedisError

from app.core.config import settings

_WINDOW_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return count
"""
_memory_lock = asyncio.Lock()
_memory_windows: dict[str, tuple[int, float]] = {}


async def enforce_auth_rate_limit(
    request: Request,
    action: str,
    limit: int,
    window_seconds: int,
    identity: str = "",
) -> None:
    """Limit requests by action, source IP, and optionally a hashed account identifier."""
    source_ip = request.client.host if request.client else "unknown"
    material = f"{action}\0{source_ip}\0{identity.casefold()}".encode("utf-8")
    digest = hashlib.sha256(material).hexdigest()
    key = f"bizflow:auth-rate:{action}:{digest}"
    client = getattr(request.app.state, "redis", None)

    if client is not None:
        try:
            count = int(await client.eval(_WINDOW_SCRIPT, 1, key, window_seconds))
            if count <= limit:
                return
            retry_after = max(1, int(await client.ttl(key)))
            _raise_limited(retry_after)
        except RedisError:
            if settings.environment.lower() == "production":
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Authentication service temporarily unavailable",
                ) from None

    if settings.environment.lower() == "production":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication rate limiting is unavailable",
        )

    now = time.monotonic()
    async with _memory_lock:
        count, reset_at = _memory_windows.get(key, (0, now + window_seconds))
        if now >= reset_at:
            count, reset_at = 0, now + window_seconds
        count += 1
        _memory_windows[key] = (count, reset_at)
        if len(_memory_windows) > 20_000:
            for stale_key, (_, stale_reset) in list(_memory_windows.items()):
                if stale_reset <= now:
                    _memory_windows.pop(stale_key, None)
    if count > limit:
        _raise_limited(max(1, int(reset_at - now)))


def _raise_limited(retry_after: int) -> None:
    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Too many attempts. Try again later.",
        headers={"Retry-After": str(retry_after)},
    )
