"""Organization-scoped membership administration endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import TenantAuthorizationContext, require_permission
from app.core.database import get_session
from app.models import Membership, Organization, Role, UserRole
from app.schemas.auth import MembershipStatusRequest, MessageResponse
from app.services.audit import add_audit_event

router = APIRouter(prefix="/api/v1/organizations", tags=["organization access"])


async def _ensure_another_active_owner(
    session: AsyncSession,
    membership: Membership,
) -> None:
    owner_role_id = await session.scalar(
        select(Role.id).where(
            Role.organization_id == membership.organization_id,
            Role.name == "Business Owner",
        )
    )
    if owner_role_id is None:
        return
    target_is_owner = await session.scalar(
        select(UserRole.id).where(
            UserRole.membership_id == membership.id,
            UserRole.role_id == owner_role_id,
        )
    )
    if target_is_owner is None:
        return
    active_owner_count = await session.scalar(
        select(func.count(func.distinct(Membership.id)))
        .join(UserRole, UserRole.membership_id == Membership.id)
        .where(
            Membership.organization_id == membership.organization_id,
            Membership.status == "active",
            UserRole.role_id == owner_role_id,
        )
    )
    if active_owner_count <= 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The organization must retain at least one active Business Owner",
        )


@router.patch(
    "/{organization_id}/memberships/{membership_id}/status",
    response_model=MessageResponse,
)
async def update_membership_status(
    organization_id: UUID,
    membership_id: UUID,
    payload: MembershipStatusRequest,
    request: Request,
    tenant: TenantAuthorizationContext = Depends(require_permission("users.update")),
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    async with session.begin_nested():
        await session.scalar(
            select(Organization.id)
            .where(Organization.id == tenant.organization_id)
            .with_for_update()
        )
        membership = await session.scalar(
            select(Membership)
            .where(
                Membership.id == membership_id,
                Membership.organization_id == tenant.organization_id,
            )
            .with_for_update()
        )
        if membership is None:
            raise HTTPException(status_code=404, detail="Membership not found")
        if payload.status == "suspended" and membership.status == "active":
            await _ensure_another_active_owner(session, membership)
        membership.status = payload.status
        add_audit_event(
            session,
            request,
            organization_id=tenant.organization_id,
            user_id=tenant.auth.user.id,
            action=f"member.{payload.status}",
            entity_type="membership",
            entity_id=membership.id,
        )
    await session.commit()
    return MessageResponse(message="Membership status updated")


@router.delete(
    "/{organization_id}/memberships/{membership_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def revoke_membership(
    organization_id: UUID,
    membership_id: UUID,
    request: Request,
    response: Response,
    tenant: TenantAuthorizationContext = Depends(require_permission("users.delete")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    async with session.begin_nested():
        await session.scalar(
            select(Organization.id)
            .where(Organization.id == tenant.organization_id)
            .with_for_update()
        )
        membership = await session.scalar(
            select(Membership)
            .where(
                Membership.id == membership_id,
                Membership.organization_id == tenant.organization_id,
            )
            .with_for_update()
        )
        if membership is None:
            raise HTTPException(status_code=404, detail="Membership not found")
        if membership.status == "active":
            await _ensure_another_active_owner(session, membership)
        membership.status = "revoked"
        add_audit_event(
            session,
            request,
            organization_id=tenant.organization_id,
            user_id=tenant.auth.user.id,
            action="member.revoked",
            entity_type="membership",
            entity_id=membership.id,
        )
    await session.commit()
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
