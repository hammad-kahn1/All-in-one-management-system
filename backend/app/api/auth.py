"""Registration, credential, token-rotation, and session endpoints."""

import hmac
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.email import (
    send_activation_email,
    send_invitation_email,
    send_password_reset_email,
    send_verification_email,
)
from app.auth.jwt_tokens import (
    InvalidApplicationToken,
    create_access_token,
    create_csrf_token,
    decode_application_token,
)
from app.auth.passwords import (
    DUMMY_PASSWORD_HASH,
    hash_password,
    password_hash_needs_rehash,
    verify_password,
)
from app.auth.rate_limit import enforce_auth_rate_limit
from app.auth.tokens import create_opaque_token, hash_token
from app.core.config import settings
from app.core.database import get_session
from app.db.seed import PERMISSIONS, ROLE_PERMISSIONS
from app.models import (
    Branch,
    EmailVerificationToken,
    Membership,
    Organization,
    PasswordResetToken,
    Permission,
    RefreshToken,
    Role,
    RolePermission,
    User,
    UserRole,
    UserSession,
)
from app.schemas.auth import (
    AcceptInviteRequest,
    AuthTokenResponse,
    ChangePasswordRequest,
    CurrentUserResponse,
    CurrentPasswordRequest,
    EmailRequest,
    LoginRequest,
    MessageResponse,
    OrganizationAccess,
    PermissionScope,
    ProfileUpdateRequest,
    ReactivateRequest,
    RegisterRequest,
    ResetPasswordRequest,
    SessionResponse,
    TokenRequest,
)

router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])

VERIFY_EMAIL_TTL = timedelta(hours=24)
PASSWORD_RESET_TTL = timedelta(minutes=30)
ACTIVATION_TTL = timedelta(minutes=30)


def _now() -> datetime:
    return datetime.now(UTC)


def _request_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _set_auth_cookies(response: Response, refresh_token: str, csrf_token: str, expires_at: datetime) -> None:
    max_age = max(0, int((expires_at - _now()).total_seconds()))
    common = {
        "max_age": max_age,
        "path": "/",
        "secure": settings.cookie_secure,
        "samesite": settings.auth_cookie_same_site.lower(),
    }
    response.set_cookie(
        settings.refresh_cookie_name,
        refresh_token,
        httponly=True,
        **common,
    )
    response.set_cookie(
        settings.csrf_cookie_name,
        csrf_token,
        httponly=False,
        **common,
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"


def _clear_auth_cookies(response: Response) -> None:
    for name in (settings.refresh_cookie_name, settings.csrf_cookie_name):
        response.delete_cookie(
            name,
            path="/",
            secure=settings.cookie_secure,
            httponly=name == settings.refresh_cookie_name,
            samesite=settings.auth_cookie_same_site.lower(),
        )
    response.headers["Cache-Control"] = "no-store"


def _csrf_session_id(request: Request) -> uuid.UUID:
    cookie_token = request.cookies.get(settings.csrf_cookie_name, "")
    header_token = request.headers.get("X-CSRF-Token", "")
    if not cookie_token or not header_token or not hmac.compare_digest(cookie_token, header_token):
        raise HTTPException(status_code=403, detail="CSRF validation failed")
    try:
        claims = decode_application_token(cookie_token, "csrf")
        return uuid.UUID(str(claims["sid"]))
    except (InvalidApplicationToken, KeyError, ValueError):
        raise HTTPException(status_code=403, detail="CSRF validation failed") from None


def _unauthorized_refresh() -> JSONResponse:
    response = JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED,
        content={"detail": "Invalid or expired refresh token"},
        headers={"WWW-Authenticate": "Bearer"},
    )
    _clear_auth_cookies(response)
    return response


async def _new_email_verification(
    session: AsyncSession,
    user: User,
    purpose: str,
    ttl: timedelta,
    membership_id: uuid.UUID | None = None,
) -> str:
    await session.execute(
        update(EmailVerificationToken)
        .where(
            EmailVerificationToken.user_id == user.id,
            EmailVerificationToken.purpose == purpose,
            EmailVerificationToken.membership_id == membership_id,
            EmailVerificationToken.used_at.is_(None),
        )
        .values(used_at=_now())
    )
    raw_token = create_opaque_token()
    session.add(
        EmailVerificationToken(
            user_id=user.id,
            membership_id=membership_id,
            token_hash=hash_token(raw_token),
            purpose=purpose,
            expires_at=_now() + ttl,
        )
    )
    return raw_token


async def _revoke_user_sessions(session: AsyncSession, user_id: uuid.UUID) -> None:
    now = _now()
    session_ids = select(UserSession.id).where(UserSession.user_id == user_id)
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.session_id.in_(session_ids), RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await session.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )


@router.post("/register", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await enforce_auth_rate_limit(
        request, "register", settings.register_rate_limit, 3600, payload.email
    )
    raw_verification_token = ""
    try:
        async with session.begin():
            email_exists = await session.scalar(
                select(User.id).where(func.lower(User.email) == payload.email)
            )
            slug_exists = await session.scalar(
                select(Organization.id).where(
                    Organization.slug == payload.organization_slug
                )
            )
            if email_exists is not None or slug_exists is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Email address or organization URL is unavailable",
                )

            user = User(
                full_name=payload.full_name,
                email=payload.email,
                password_hash=await hash_password(payload.password),
                is_active=False,
                is_verified=False,
            )
            organization = Organization(
                name=payload.organization_name,
                slug=payload.organization_slug,
            )
            branch = Branch(
                organization=organization,
                name=payload.branch_name,
                code=payload.branch_code,
            )
            membership = Membership(
                organization=organization,
                user=user,
                status="active",
            )
            roles = {
                name: Role(
                    organization=organization,
                    name=name,
                    description=f"Default {name.lower()} role.",
                    is_system_role=True,
                )
                for name in ROLE_PERMISSIONS
            }
            session.add_all([user, organization, branch, membership, *roles.values()])
            await session.flush()

            permissions: dict[str, Permission] = {}
            for permission_key, description in PERMISSIONS.items():
                permission = await session.scalar(
                    select(Permission).where(Permission.key == permission_key)
                )
                if permission is None:
                    permission = Permission(key=permission_key, description=description)
                    session.add(permission)
                    await session.flush()
                permissions[permission_key] = permission

            for role_name, permission_keys in ROLE_PERMISSIONS.items():
                for permission_key in sorted(permission_keys):
                    session.add(
                        RolePermission(
                            role_id=roles[role_name].id,
                            permission_id=permissions[permission_key].id,
                        )
                    )

            session.add(
                UserRole(
                    organization_id=organization.id,
                    membership_id=membership.id,
                    role_id=roles["Business Owner"].id,
                )
            )
            raw_verification_token = await _new_email_verification(
                session, user, "verify_email", VERIFY_EMAIL_TTL
            )
    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email address or organization URL is unavailable",
        ) from None

    background_tasks.add_task(send_verification_email, payload.email, raw_verification_token)
    return MessageResponse(message="Registration received. Check your email to verify your account.")


@router.post("/login", response_model=AuthTokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> AuthTokenResponse:
    await enforce_auth_rate_limit(
        request, "login", settings.login_rate_limit, 900, payload.email
    )
    async with session.begin():
        user = await session.scalar(
            select(User)
            .where(func.lower(User.email) == payload.email)
            .with_for_update()
        )
        password_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
        password_ok = await verify_password(payload.password, password_hash)
        if user is None or not password_ok or not user.is_active or not user.is_verified:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if await password_hash_needs_rehash(user.password_hash):
            user.password_hash = await hash_password(payload.password)

        now = _now()
        session_expires_at = now + timedelta(days=settings.refresh_token_days)
        user_session = UserSession(
            user_id=user.id,
            expires_at=session_expires_at,
            last_used_at=now,
            user_agent=request.headers.get("user-agent", "")[:512] or None,
            ip_address=_request_ip(request),
        )
        session.add(user_session)
        await session.flush()

        raw_refresh_token = create_opaque_token()
        session.add(
            RefreshToken(
                session_id=user_session.id,
                family_id=uuid.uuid4(),
                token_hash=hash_token(raw_refresh_token),
                expires_at=session_expires_at,
            )
        )
        access_token, expires_in = create_access_token(user.id, user_session.id)
        csrf_token = create_csrf_token(user_session.id, session_expires_at)

    _set_auth_cookies(response, raw_refresh_token, csrf_token, session_expires_at)
    return AuthTokenResponse(access_token=access_token, expires_in=expires_in)


@router.post("/refresh", response_model=AuthTokenResponse, responses={401: {"description": "Invalid refresh token"}})
async def refresh(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> AuthTokenResponse | JSONResponse:
    raw_token = request.cookies.get(settings.refresh_cookie_name, "")
    if not raw_token:
        return _unauthorized_refresh()
    csrf_session_id = _csrf_session_id(request)
    raw_hash = hash_token(raw_token)
    now = _now()
    compromised = False
    invalid = False
    new_raw_token = ""
    new_csrf_token = ""
    session_expires_at = now
    access_token = ""
    expires_in = 0

    async with session.begin():
        token = await session.scalar(
            select(RefreshToken)
            .where(RefreshToken.token_hash == raw_hash)
            .with_for_update()
        )
        if token is None:
            invalid = True
        elif token.session_id != csrf_session_id:
            raise HTTPException(status_code=403, detail="CSRF validation failed")
        else:
            user_session = await session.scalar(
                select(UserSession)
                .where(UserSession.id == token.session_id)
                .with_for_update()
            )
            user = (
                await session.get(User, user_session.user_id)
                if user_session is not None
                else None
            )
            replayed = token.used_at is not None or token.revoked_at is not None
            expired = (
                token.expires_at <= now
                or user_session is None
                or user_session.expires_at <= now
                or user_session.revoked_at is not None
                or user is None
                or not user.is_active
                or not user.is_verified
            )
            if replayed:
                compromised = True
                await session.execute(
                    update(RefreshToken)
                    .where(
                        RefreshToken.family_id == token.family_id,
                        RefreshToken.revoked_at.is_(None),
                    )
                    .values(revoked_at=now)
                )
                if user_session is not None and user_session.revoked_at is None:
                    user_session.revoked_at = now
            elif expired:
                invalid = True
                if user_session is not None and user_session.revoked_at is None:
                    user_session.revoked_at = now
                await session.execute(
                    update(RefreshToken)
                    .where(
                        RefreshToken.session_id == token.session_id,
                        RefreshToken.revoked_at.is_(None),
                    )
                    .values(revoked_at=now)
                )
            else:
                token.used_at = now
                user_session.last_used_at = now
                session_expires_at = user_session.expires_at
                new_raw_token = create_opaque_token()
                replacement = RefreshToken(
                    session_id=user_session.id,
                    family_id=token.family_id,
                    token_hash=hash_token(new_raw_token),
                    expires_at=session_expires_at,
                )
                session.add(replacement)
                await session.flush()
                token.replaced_by_id = replacement.id
                access_token, expires_in = create_access_token(user.id, user_session.id)
                new_csrf_token = create_csrf_token(user_session.id, session_expires_at)

    if compromised or invalid:
        return _unauthorized_refresh()
    _set_auth_cookies(response, new_raw_token, new_csrf_token, session_expires_at)
    return AuthTokenResponse(access_token=access_token, expires_in=expires_in)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> Response:
    raw_token = request.cookies.get(settings.refresh_cookie_name, "")
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    if not raw_token:
        _clear_auth_cookies(response)
        return response

    csrf_session_id = _csrf_session_id(request)
    now = _now()
    async with session.begin():
        token = await session.scalar(
            select(RefreshToken)
            .where(RefreshToken.token_hash == hash_token(raw_token))
            .with_for_update()
        )
        if token is not None:
            if token.session_id != csrf_session_id:
                raise HTTPException(status_code=403, detail="CSRF validation failed")
            user_session = await session.get(UserSession, token.session_id)
            if user_session is not None and user_session.revoked_at is None:
                user_session.revoked_at = now
            await session.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.session_id == token.session_id,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )
    _clear_auth_cookies(response)
    return response


@router.get("/profile", response_model=CurrentUserResponse)
@router.get("/me", response_model=CurrentUserResponse)
async def get_me(
    auth: AuthContext = Depends(get_auth_context),
    session: AsyncSession = Depends(get_session),
) -> CurrentUserResponse:
    memberships = (
        await session.scalars(
            select(Membership)
            .where(Membership.user_id == auth.user.id)
            .order_by(Membership.organization_id)
        )
    ).all()
    organizations: list[OrganizationAccess] = []
    for membership in memberships:
        organization = await session.get(Organization, membership.organization_id)
        if organization is None:
            continue
        roles = list(
            (
                await session.scalars(
                    select(Role.name)
                    .join(UserRole, UserRole.role_id == Role.id)
                    .where(
                        UserRole.membership_id == membership.id,
                        Role.organization_id == membership.organization_id,
                    )
                    .distinct()
                )
            ).all()
        )
        permissions: list[str] = []
        permission_scopes: list[PermissionScope] = []
        if membership.status == "active":
            scope_rows = (
                await session.execute(
                    select(Permission.key, UserRole.branch_id)
                    .join(RolePermission, RolePermission.permission_id == Permission.id)
                    .join(Role, Role.id == RolePermission.role_id)
                    .join(UserRole, UserRole.role_id == Role.id)
                    .where(
                        UserRole.membership_id == membership.id,
                        UserRole.organization_id == membership.organization_id,
                        Role.organization_id == membership.organization_id,
                    )
                    .distinct()
                    .order_by(Permission.key, UserRole.branch_id)
                )
            ).all()
            permission_scopes = [
                PermissionScope(key=key, branch_id=branch_id)
                for key, branch_id in scope_rows
            ]
            permissions = sorted({scope.key for scope in permission_scopes})
        organizations.append(
            OrganizationAccess(
                id=organization.id,
                name=organization.name,
                slug=organization.slug,
                membership_id=membership.id,
                membership_status=membership.status,
                roles=roles,
                permissions=permissions,
                permission_scopes=permission_scopes,
            )
        )
    return CurrentUserResponse(
        id=auth.user.id,
        full_name=auth.user.full_name,
        email=auth.user.email,
        is_active=auth.user.is_active,
        is_verified=auth.user.is_verified,
        created_at=auth.user.created_at,
        organizations=organizations,
    )


@router.patch("/profile", response_model=CurrentUserResponse)
@router.patch("/me", response_model=CurrentUserResponse)
async def update_me(
    payload: ProfileUpdateRequest,
    auth: AuthContext = Depends(get_auth_context),
    session: AsyncSession = Depends(get_session),
) -> CurrentUserResponse:
    async with session.begin_nested():
        user = await session.get(User, auth.user.id, with_for_update=True)
        user.full_name = payload.full_name
    await session.commit()
    return await get_me(auth, session)


@router.get("/sessions", response_model=list[SessionResponse])
async def list_sessions(
    auth: AuthContext = Depends(get_auth_context),
    session: AsyncSession = Depends(get_session),
) -> list[SessionResponse]:
    now = _now()
    sessions = (
        await session.scalars(
            select(UserSession)
            .where(
                UserSession.user_id == auth.user.id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
            .order_by(UserSession.created_at.desc())
        )
    ).all()
    return [
        SessionResponse(
            id=item.id,
            created_at=item.created_at,
            last_used_at=item.last_used_at,
            expires_at=item.expires_at,
            user_agent=item.user_agent,
            ip_address=str(item.ip_address) if item.ip_address is not None else None,
            is_current=item.id == auth.session.id,
        )
        for item in sessions
    ]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_session(
    session_id: uuid.UUID,
    response: Response,
    auth: AuthContext = Depends(get_auth_context),
    session: AsyncSession = Depends(get_session),
) -> Response:
    async with session.begin_nested():
        target = await session.scalar(
            select(UserSession)
            .where(
                UserSession.id == session_id,
                UserSession.user_id == auth.user.id,
            )
            .with_for_update()
        )
        if target is None:
            raise HTTPException(status_code=404, detail="Session not found")
        if target.revoked_at is None:
            target.revoked_at = _now()
            await session.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.session_id == target.id,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=target.revoked_at)
            )
    await session.commit()
    if session_id == auth.session.id:
        _clear_auth_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post("/change-password", response_model=MessageResponse)
async def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    auth: AuthContext = Depends(get_auth_context),
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    async with session.begin_nested():
        user = await session.get(User, auth.user.id, with_for_update=True)
        if not await verify_password(payload.current_password, user.password_hash):
            raise HTTPException(status_code=400, detail="Current password is incorrect")
        user.password_hash = await hash_password(payload.new_password)
        await _revoke_user_sessions(session, user.id)
    await session.commit()
    _clear_auth_cookies(response)
    return MessageResponse(message="Password changed. Sign in again on your devices.")


@router.post("/deactivate-account", response_model=MessageResponse)
async def deactivate_account(
    payload: CurrentPasswordRequest,
    response: Response,
    auth: AuthContext = Depends(get_auth_context),
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    async with session.begin_nested():
        user = await session.get(User, auth.user.id, with_for_update=True)
        if not await verify_password(payload.current_password, user.password_hash):
            raise HTTPException(status_code=400, detail="Current password is incorrect")
        owner_org_ids = list(
            (
                await session.scalars(
                select(Membership.organization_id)
                    .join(UserRole, UserRole.membership_id == Membership.id)
                    .join(Role, Role.id == UserRole.role_id)
                    .where(
                        Membership.user_id == user.id,
                        Membership.status == "active",
                        Role.name == "Business Owner",
                    )
                    .distinct()
                    .order_by(Membership.organization_id)
                )
            )
            .all()
        )
        for owner_org_id in owner_org_ids:
            await session.scalar(
                select(Organization.id)
                .where(Organization.id == owner_org_id)
                .with_for_update()
            )
            owner_count = await session.scalar(
                select(func.count(func.distinct(Membership.id)))
                .join(UserRole, UserRole.membership_id == Membership.id)
                .join(Role, Role.id == UserRole.role_id)
                .where(
                    Membership.organization_id == owner_org_id,
                    Membership.status == "active",
                    Role.name == "Business Owner",
                )
            )
            if owner_count <= 1:
                raise HTTPException(
                    status_code=409,
                    detail="Transfer Business Owner access before deactivating this account",
                )
        user.is_active = False
        await _revoke_user_sessions(session, user.id)
    await session.commit()
    _clear_auth_cookies(response)
    return MessageResponse(message="Account deactivated")


@router.post("/reactivate-account", response_model=MessageResponse, status_code=status.HTTP_202_ACCEPTED)
async def request_account_reactivation(
    payload: ReactivateRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await enforce_auth_rate_limit(
        request, "reactivate", settings.recovery_rate_limit, 3600, payload.email
    )
    activation_token: str | None = None
    async with session.begin():
        user = await session.scalar(
            select(User).where(func.lower(User.email) == payload.email).with_for_update()
        )
        password_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
        password_ok = await verify_password(payload.password, password_hash)
        if user is not None and user.is_verified and not user.is_active and password_ok:
            activation_token = await _new_email_verification(
                session, user, "activate_account", ACTIVATION_TTL
            )
    if activation_token is not None:
        background_tasks.add_task(send_activation_email, payload.email, activation_token)
    return MessageResponse(
        message="If the account can be reactivated, instructions will be sent to that address."
    )


@router.post("/forgot-password", response_model=MessageResponse, status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(
    payload: EmailRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await enforce_auth_rate_limit(
        request, "forgot-password", settings.recovery_rate_limit, 3600, payload.email
    )
    raw_token: str | None = None
    async with session.begin():
        user = await session.scalar(
            select(User).where(func.lower(User.email) == payload.email).with_for_update()
        )
        if user is not None and user.is_active and user.is_verified:
            now = _now()
            await session.execute(
                update(PasswordResetToken)
                .where(
                    PasswordResetToken.user_id == user.id,
                    PasswordResetToken.used_at.is_(None),
                )
                .values(used_at=now)
            )
            raw_token = create_opaque_token()
            session.add(
                PasswordResetToken(
                    user_id=user.id,
                    token_hash=hash_token(raw_token),
                    expires_at=now + PASSWORD_RESET_TTL,
                )
            )
    if raw_token is not None:
        background_tasks.add_task(send_password_reset_email, payload.email, raw_token)
    return MessageResponse(
        message="If an account matches that address, password reset instructions will be sent."
    )


@router.post("/reset-password", response_model=MessageResponse)
async def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await enforce_auth_rate_limit(request, "reset-password", 10, 3600)
    now = _now()
    async with session.begin():
        token = await session.scalar(
            select(PasswordResetToken)
            .where(PasswordResetToken.token_hash == hash_token(payload.token))
            .with_for_update()
        )
        if token is None or token.used_at is not None or token.expires_at <= now:
            raise HTTPException(status_code=400, detail="Invalid or expired reset token")
        user = await session.get(User, token.user_id, with_for_update=True)
        if user is None or not user.is_active:
            raise HTTPException(status_code=400, detail="Invalid or expired reset token")
        user.password_hash = await hash_password(payload.new_password)
        token.used_at = now
        await session.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        await _revoke_user_sessions(session, user.id)
    return MessageResponse(message="Password reset. Sign in with your new password.")


@router.post("/verify-email", response_model=MessageResponse)
async def verify_email(
    payload: TokenRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await enforce_auth_rate_limit(request, "verify-email", 10, 3600)
    now = _now()
    async with session.begin():
        token = await session.scalar(
            select(EmailVerificationToken)
            .where(EmailVerificationToken.token_hash == hash_token(payload.token))
            .with_for_update()
        )
        if token is None or token.used_at is not None or token.expires_at <= now:
            raise HTTPException(status_code=400, detail="Invalid or expired verification token")
        user = await session.get(User, token.user_id, with_for_update=True)
        if user is None:
            raise HTTPException(status_code=400, detail="Invalid or expired verification token")
        if token.purpose == "activate_account" and not user.is_verified:
            raise HTTPException(status_code=400, detail="Invalid or expired verification token")
        user.is_verified = True
        user.is_active = True
        token.used_at = now
        await session.execute(
            update(EmailVerificationToken)
            .where(
                EmailVerificationToken.user_id == user.id,
                EmailVerificationToken.purpose == token.purpose,
                EmailVerificationToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
    return MessageResponse(message="Email verified. You can now sign in.")


@router.post("/accept-invite", response_model=MessageResponse)
async def accept_invitation(
    payload: AcceptInviteRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await enforce_auth_rate_limit(request, "accept-invite", 10, 3600)
    now = _now()
    async with session.begin():
        invitation = await session.scalar(
            select(EmailVerificationToken)
            .where(
                EmailVerificationToken.token_hash == hash_token(payload.token),
                EmailVerificationToken.membership_id.is_not(None),
                EmailVerificationToken.used_at.is_(None),
                EmailVerificationToken.expires_at > now,
            )
            .with_for_update()
        )
        if invitation is None or invitation.membership_id is None:
            raise HTTPException(status_code=400, detail="Invalid or expired invitation")
        membership = await session.scalar(
            select(Membership)
            .where(
                Membership.id == invitation.membership_id,
                Membership.status == "invited",
            )
            .with_for_update()
        )
        user = await session.get(User, invitation.user_id, with_for_update=True)
        if membership is None or user is None or not user.is_active and user.is_verified:
            raise HTTPException(status_code=400, detail="Invalid or expired invitation")
        if not user.is_verified:
            if payload.new_password is None:
                raise HTTPException(status_code=422, detail="Set a password to accept this invitation")
            user.password_hash = await hash_password(payload.new_password)
        elif payload.new_password is not None:
            raise HTTPException(status_code=400, detail="This account already has a password")
        user.is_verified = True
        user.is_active = True
        membership.status = "active"
        membership.joined_at = now
        invitation.used_at = now
        await session.execute(
            update(EmailVerificationToken)
            .where(
                EmailVerificationToken.membership_id == membership.id,
                EmailVerificationToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
    return MessageResponse(message="Invitation accepted. You can now sign in.")


@router.post("/resend-verification", response_model=MessageResponse, status_code=status.HTTP_202_ACCEPTED)
async def resend_verification(
    payload: EmailRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await enforce_auth_rate_limit(
        request, "resend-verification", settings.recovery_rate_limit, 3600, payload.email
    )
    raw_token: str | None = None
    async with session.begin():
        user = await session.scalar(
            select(User).where(func.lower(User.email) == payload.email).with_for_update()
        )
        if user is not None and not user.is_verified:
            raw_token = await _new_email_verification(
                session, user, "verify_email", VERIFY_EMAIL_TTL
            )
    if raw_token is not None:
        background_tasks.add_task(send_verification_email, payload.email, raw_token)
    return MessageResponse(
        message="If the account needs verification, instructions will be sent to that address."
    )
