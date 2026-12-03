"""Server-side access-token verification and tenant-aware RBAC dependencies."""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt_tokens import InvalidApplicationToken, decode_application_token
from app.core.database import get_session
from app.models import (
    Branch,
    Membership,
    Organization,
    Permission,
    Role,
    RolePermission,
    User,
    UserRole,
    UserSession,
)

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True, slots=True)
class AuthContext:
    user: User
    session: UserSession


@dataclass(frozen=True, slots=True)
class TenantAuthorizationContext:
    auth: AuthContext
    membership: Membership
    organization_id: UUID
    branch_id: UUID | None


async def get_auth_context(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_session),
) -> AuthContext:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        claims = decode_application_token(credentials.credentials, "access")
        user_id = UUID(str(claims["sub"]))
        session_id = UUID(str(claims["sid"]))
    except (InvalidApplicationToken, KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    result = await session.execute(
        select(User, UserSession)
        .join(UserSession, UserSession.user_id == User.id)
        .where(User.id == user_id, UserSession.id == session_id)
    )
    row = result.first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user, user_session = row
    now = datetime.now(UTC)
    if (
        user_session.revoked_at is not None
        or user_session.expires_at <= now
        or not user.is_active
        or not user.is_verified
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    request.state.auth_session_id = user_session.id
    return AuthContext(user=user, session=user_session)


def require_permission(permission_key: str):
    """Require active tenant membership and a server-stored, branch-valid permission."""

    async def dependency(
        request: Request,
        auth: AuthContext = Depends(get_auth_context),
        session: AsyncSession = Depends(get_session),
    ) -> TenantAuthorizationContext:
        raw_organization_id = (
            request.path_params.get("organization_id")
            or request.query_params.get("organization_id")
            or request.headers.get("x-organization-id")
        )
        raw_branch_id = request.path_params.get("branch_id") or request.query_params.get("branch_id")
        try:
            organization_id = UUID(str(raw_organization_id))
            branch_id = UUID(str(raw_branch_id)) if raw_branch_id else None
        except (TypeError, ValueError):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A valid organization ID is required",
            ) from None

        membership = await session.scalar(
            select(Membership).where(
                Membership.organization_id == organization_id,
                Membership.user_id == auth.user.id,
                Membership.status == "active",
            )
        )
        if membership is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Active organization membership required",
            )

        organization_is_active = await session.scalar(
            select(Organization.is_active).where(Organization.id == organization_id)
        )
        if organization_is_active is not True:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Organization is inactive",
            )

        if branch_id is not None:
            branch_exists = await session.scalar(
                select(Branch.id).where(
                    Branch.id == branch_id,
                    Branch.organization_id == organization_id,
                    Branch.is_active.is_(True),
                )
            )
            if branch_exists is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Branch not found",
                )

        assignment_scope = (
            or_(UserRole.branch_id.is_(None), UserRole.branch_id == branch_id)
            if branch_id is not None
            else UserRole.branch_id.is_(None)
        )
        permission_id = await session.scalar(
            select(Permission.id)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(Role, Role.id == RolePermission.role_id)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(
                Permission.key == permission_key,
                Role.organization_id == organization_id,
                UserRole.organization_id == organization_id,
                UserRole.membership_id == membership.id,
                assignment_scope,
            )
            .limit(1)
        )
        if permission_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Permission denied",
            )
        return TenantAuthorizationContext(
            auth=auth,
            membership=membership,
            organization_id=organization_id,
            branch_id=branch_id,
        )

    return dependency
