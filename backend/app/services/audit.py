"""Small helper for tenant-scoped administrative audit records."""

from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog


def add_audit_event(
    session: AsyncSession,
    request: Request,
    *,
    organization_id: UUID,
    user_id: UUID,
    action: str,
    entity_type: str,
    entity_id: UUID | None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Queue a minimal audit event; callers commit it with their domain write."""
    session.add(
        AuditLog(
            organization_id=organization_id,
            user_id=user_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            event_metadata=metadata or {},
            ip_address=request.client.host if request.client else None,
        )
    )
