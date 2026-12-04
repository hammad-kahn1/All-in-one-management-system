"""Tenant-scoped dashboard and administration APIs."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import AuthContext, TenantAuthorizationContext, get_auth_context, require_permission
from app.auth.email import send_invitation_email
from app.auth.passwords import hash_password
from app.auth.rate_limit import enforce_auth_rate_limit
from app.auth.tokens import create_opaque_token, hash_token
from app.core.database import get_session
from app.db.seed import PERMISSIONS
from app.services.accounting import profit_and_loss
from app.models import (
    AuditLog,
    Branch,
    Customer,
    Invoice,
    Membership,
    Organization,
    Permission,
    RefreshToken,
    Role,
    RolePermission,
    Supplier,
    User,
    UserRole,
    UserSession,
    Invoice,
    SupplierBill,
)
from app.schemas.admin import (
    AuditLogPage,
    AuditLogResponse,
    BranchCreateRequest,
    BranchResponse,
    BranchUpdateRequest,
    DashboardMetric,
    DashboardOverview,
    InviteMemberRequest,
    MemberPage,
    MemberResponse,
    MemberRoleResponse,
    OrganizationResponse,
    OrganizationUpdateRequest,
    PermissionResponse,
    RoleCreateRequest,
    RoleAssignmentRequest,
    RoleResponse,
    RoleUpdateRequest,
)
from app.schemas.auth import MessageResponse
from app.services.audit import add_audit_event

router = APIRouter(prefix="/api/v1/organizations", tags=["organization administration"])
INVITATION_TTL = timedelta(days=7)
MAX_PAGE_SIZE = 100


def _now() -> datetime:
    return datetime.now(UTC)


async def _actor_permissions(
    session: AsyncSession, tenant: TenantAuthorizationContext
) -> set[str]:
    values = await session.scalars(
        select(Permission.key)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(
            UserRole.organization_id == tenant.organization_id,
            UserRole.membership_id == tenant.membership.id,
            Role.organization_id == tenant.organization_id,
            UserRole.branch_id.is_(None),
        )
    )
    return set(values.all())


async def _permissions_for_roles(
    session: AsyncSession, role_ids: list[UUID], organization_id: UUID
) -> set[str]:
    if not role_ids:
        return set()
    values = await session.scalars(
        select(Permission.key)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .where(Role.id.in_(role_ids), Role.organization_id == organization_id)
    )
    return set(values.all())


async def _validate_role_assignments(
    session: AsyncSession,
    tenant: TenantAuthorizationContext,
    assignments: list[tuple[UUID, UUID | None]],
) -> list[Role]:
    role_ids = list({role_id for role_id, _ in assignments})
    roles = list(
        (
            await session.scalars(
                select(Role).where(
                    Role.id.in_(role_ids),
                    Role.organization_id == tenant.organization_id,
                )
            )
        ).all()
    )
    role_by_id = {role.id: role for role in roles}
    if len(role_by_id) != len(role_ids):
        raise HTTPException(status_code=404, detail="One or more roles were not found")

    for _, branch_id in assignments:
        if branch_id is not None:
            valid_branch = await session.scalar(
                select(Branch.id).where(
                    Branch.id == branch_id,
                    Branch.organization_id == tenant.organization_id,
                    Branch.is_active.is_(True),
                )
            )
            if valid_branch is None:
                raise HTTPException(status_code=404, detail="Branch not found")

    caller_permissions = await _actor_permissions(session, tenant)
    assigned_permissions = await _permissions_for_roles(
        session, role_ids, tenant.organization_id
    )
    if not assigned_permissions.issubset(caller_permissions):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot assign permissions you do not hold",
        )
    return roles


async def _protect_last_owner_removal(
    session: AsyncSession,
    membership: Membership,
    new_role_ids: set[UUID],
) -> None:
    owner_role_id = await session.scalar(
        select(Role.id).where(
            Role.organization_id == membership.organization_id,
            Role.name == "Business Owner",
        )
    )
    if owner_role_id is None or owner_role_id in new_role_ids:
        return
    currently_owner = await session.scalar(
        select(UserRole.id).where(
            UserRole.membership_id == membership.id,
            UserRole.organization_id == membership.organization_id,
            UserRole.role_id == owner_role_id,
        )
    )
    if currently_owner is None:
        return
    owner_count = await session.scalar(
        select(func.count(func.distinct(Membership.id)))
        .join(UserRole, UserRole.membership_id == Membership.id)
        .where(
            Membership.organization_id == membership.organization_id,
            Membership.status == "active",
            UserRole.role_id == owner_role_id,
        )
    ) or 0
    if owner_count <= 1:
        raise HTTPException(
            status_code=409,
            detail="The organization must retain at least one active Business Owner",
        )


async def _member_response(
    session: AsyncSession, membership: Membership, user: User, organization_id: UUID
) -> MemberResponse:
    assignments = (
        await session.execute(
            select(Role, Branch)
            .join(UserRole, UserRole.role_id == Role.id)
            .outerjoin(Branch, Branch.id == UserRole.branch_id)
            .where(
                UserRole.membership_id == membership.id,
                UserRole.organization_id == organization_id,
                Role.organization_id == organization_id,
            )
            .order_by(Role.name)
        )
    ).all()
    last_activity = await session.scalar(
        select(func.max(AuditLog.created_at)).where(
            AuditLog.organization_id == organization_id,
            AuditLog.user_id == user.id,
        )
    )
    return MemberResponse(
        membership_id=membership.id,
        user_id=user.id,
        full_name=user.full_name,
        email=user.email,
        is_active=user.is_active,
        is_verified=user.is_verified,
        status=membership.status,
        joined_at=membership.joined_at,
        roles=[
            MemberRoleResponse(
                id=role.id,
                name=role.name,
                branch_id=branch.id if branch is not None else None,
                branch_name=branch.name if branch is not None else None,
            )
            for role, branch in assignments
        ],
        last_activity_at=last_activity,
    )


async def _audit_page(
    session: AsyncSession,
    organization_id: UUID,
    *,
    offset: int,
    limit: int,
    search: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    user_id: UUID | None = None,
) -> AuditLogPage:
    predicates = [AuditLog.organization_id == organization_id]
    if search:
        pattern = f"%{search.strip()}%"
        predicates.append(
            or_(
                AuditLog.action.ilike(pattern),
                AuditLog.entity_type.ilike(pattern),
                User.full_name.ilike(pattern),
            )
        )
    if start:
        predicates.append(AuditLog.created_at >= start)
    if end:
        predicates.append(AuditLog.created_at <= end)
    if user_id:
        predicates.append(AuditLog.user_id == user_id)

    count_query = select(func.count(AuditLog.id)).outerjoin(User, User.id == AuditLog.user_id).where(*predicates)
    total = await session.scalar(count_query) or 0
    rows = (
        await session.execute(
            select(AuditLog, User.full_name)
            .outerjoin(User, User.id == AuditLog.user_id)
            .where(*predicates)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return AuditLogPage(
        items=[
            AuditLogResponse(
                id=event.id,
                user_id=event.user_id,
                user_name=name,
                action=event.action,
                entity_type=event.entity_type,
                entity_id=event.entity_id,
                metadata=event.event_metadata,
                ip_address=str(event.ip_address) if event.ip_address else None,
                created_at=event.created_at,
            )
            for event, name in rows
        ],
        total=total,
        offset=offset,
        limit=limit,
    )


@router.get("/{organization_id}/dashboard/overview", response_model=DashboardOverview)
async def dashboard_overview(
    organization_id: UUID,
    branch_id: UUID | None = None,
    tenant: TenantAuthorizationContext = Depends(require_permission("dashboard.read")),
    session: AsyncSession = Depends(get_session),
) -> DashboardOverview:
    organization = await session.get(Organization, tenant.organization_id)
    member_query = select(func.count(Membership.id)).join(User, User.id == Membership.user_id).where(
        Membership.organization_id == tenant.organization_id,
        Membership.status == "active",
        User.is_active.is_(True),
    )
    if branch_id is not None:
        matching_members = select(UserRole.membership_id).where(
            UserRole.organization_id == tenant.organization_id,
            or_(UserRole.branch_id.is_(None), UserRole.branch_id == branch_id),
        ).distinct()
        member_query = member_query.where(Membership.id.in_(matching_members))
    member_count = await session.scalar(member_query) or 0
    branch_count = (
        1 if branch_id is not None else await session.scalar(
            select(func.count(Branch.id)).where(
                Branch.organization_id == tenant.organization_id,
                Branch.is_active.is_(True),
            )
        ) or 0
    )
    activity = await _audit_page(
        session, tenant.organization_id, offset=0, limit=8
    )
    module_unavailable = "The related business module is not implemented yet."
    actor_permissions = await _actor_permissions(session, tenant)

    # Customer metric
    customer_metric = DashboardMetric(
        value=await session.scalar(select(func.count(Customer.id)).where(
            Customer.organization_id == tenant.organization_id,
            Customer.archived_at.is_(None),
            Customer.status == "active",
        )) or 0,
        available=True,
        label="Active customers",
    ) if "customers.read" in actor_permissions else DashboardMetric(
        value=None,
        available=False,
        label="Customers",
        reason="Your role does not include customer access.",
    )

    # Supplier metric
    supplier_metric = DashboardMetric(
        value=await session.scalar(select(func.count(Supplier.id)).where(
            Supplier.organization_id == tenant.organization_id,
            Supplier.archived_at.is_(None),
        )) or 0,
        available=True,
        label="Active suppliers",
    ) if "suppliers.read" in actor_permissions else DashboardMetric(
        value=None,
        available=False,
        label="Suppliers",
        reason="Your role does not include supplier access.",
    )

    # Employee metric
    employee_metric = DashboardMetric(
        value=await session.scalar(select(func.count(User.id)).join(Membership, Membership.user_id == User.id).where(
            Membership.organization_id == tenant.organization_id,
            User.is_active.is_(True),
        )) or 0,
        available=True,
        label="Active employees",
    ) if "employees.read" in actor_permissions else DashboardMetric(
        value=None,
        available=False,
        label="Employees",
        reason="Your role does not include employee access.",
    )

    # Financial metrics (always compute if accounting permission exists)
    today = date.today()
    pnl = await profit_and_loss(
        session,
        organization_id=tenant.organization_id,
        date_from=today.replace(day=1),
        date_to=today,
        branch_id=tenant.branch_id or branch_id,
    )
    financial_metrics = {
        "revenue": DashboardMetric(value=float(pnl["total_revenue"]), available=True, label="Revenue (month)"),
        "expenses": DashboardMetric(value=float(pnl["total_expenses"]), available=True, label="Expenses (month)"),
        "net_profit": DashboardMetric(value=float(pnl["net_profit"]), available=True, label="Net profit (month)"),
    }

    # Sales and purchases totals
    total_sales = await session.scalar(
        select(func.sum(Invoice.grand_total)).where(
            Invoice.organization_id == tenant.organization_id,
            Invoice.status.in_(("issued", "partially_paid", "paid", "overdue")),
        )
    ) or 0
    total_purchases = await session.scalar(
        select(func.sum(SupplierBill.grand_total)).where(
            SupplierBill.organization_id == tenant.organization_id,
            SupplierBill.status.in_(("posted", "partially_paid", "paid", "overdue")),
        )
    ) or 0

    # Inventory overview - count of active inventory items
    inventory_count = await session.scalar(
        select(func.count()).select_from(Inventory).where(
            Inventory.organization_id == tenant.organization_id,
            Inventory.is_active.is_(True),
        )
    ) or 0

    # Monthly performance data (last 6 months)
    monthly_performance = []
    for i in range(6):
        month_start = date(today.year, today.month - i, 1) if today.month > i else date(today.year - 1, 12 - i + today.month, 1, 1)
        month_end = date(today.year, today.month - i + 1, 1) - timedelta(days=1) if today.month - i > 0 else date(today.year, today.month, 1) - timedelta(days=1)
        # Simplified: use P&L data for the month
        try:
            month_pnl = await profit_and_loss(
                session,
                organization_id=tenant.organization_id,
                date_from=month_start,
                date_to=month_end,
                branch_id=tenant.branch_id or branch_id,
            )
            monthly_performance.append({
                "period": month_start.strftime("%b %Y"),
                "revenue": float(month_pnl["total_revenue"]),
                "expenses": float(month_pnl["total_expenses"]),
            })
        except Exception:
            monthly_performance.append({
                "period": month_start.strftime("%b %Y"),
                "revenue": 0.0,
                "expenses": 0.0,
            })

    return DashboardOverview(
        organization=organization,
        metrics={
            "total_sales": DashboardMetric(value=float(total_sales), available=True, label="Total sales"),
            "total_purchases": DashboardMetric(value=float(total_purchases), available=True, label="Total purchases"),
            "revenue": financial_metrics["revenue"],
            "expenses": financial_metrics["expenses"],
            "net_profit": financial_metrics["net_profit"],
            "active_customers": customer_metric,
            "active_suppliers": supplier_metric,
            "active_employees": employee_metric,
            "inventory_items": DashboardMetric(value=inventory_count, available=True, label="Inventory items"),
            "active_members": DashboardMetric(value=member_count, available=True, label="Active members" if branch_id is None else "Members with branch access"),
            "active_branches": DashboardMetric(value=branch_count, available=True, label="Active branches" if branch_id is None else "Selected branch"),
        },
        recent_activity=activity.items,
        monthly_performance=monthly_performance,
    )


@router.get("/{organization_id}/users", response_model=MemberPage)
async def list_members(
    organization_id: UUID,
    search: str | None = Query(default=None, max_length=160),
    member_status: str | None = Query(default=None, alias="status"),
    role_id: UUID | None = None,
    branch_id: UUID | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=MAX_PAGE_SIZE),
    tenant: TenantAuthorizationContext = Depends(require_permission("users.read")),
    session: AsyncSession = Depends(get_session),
) -> MemberPage:
    statement = (
        select(Membership.id)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == tenant.organization_id)
    )
    if search:
        pattern = f"%{search.strip()}%"
        statement = statement.where(
            or_(User.full_name.ilike(pattern), User.email.ilike(pattern))
        )
    if member_status:
        if member_status not in {"invited", "active", "suspended", "revoked"}:
            raise HTTPException(status_code=422, detail="Unsupported membership status")
        statement = statement.where(Membership.status == member_status)
    if role_id or branch_id:
        statement = statement.join(
            UserRole,
            (UserRole.membership_id == Membership.id)
            & (UserRole.organization_id == tenant.organization_id),
        )
    if role_id:
        statement = statement.where(UserRole.role_id == role_id)
    if branch_id:
        statement = statement.where(or_(UserRole.branch_id.is_(None), UserRole.branch_id == branch_id))
    total = await session.scalar(select(func.count()).select_from(statement.distinct().subquery())) or 0
    member_count = await session.scalar(
        select(func.count(Membership.id)).where(Membership.organization_id == tenant.organization_id)
    ) or 0
    status_rows = (
        await session.execute(
            select(Membership.status, func.count(Membership.id))
            .where(Membership.organization_id == tenant.organization_id)
            .group_by(Membership.status)
        )
    ).all()
    status_counts = {key: count for key, count in status_rows}
    ids = list(
        (
            await session.scalars(
                statement.distinct()
                .order_by(Membership.id)
                .offset(offset)
                .limit(limit)
            )
        ).all()
    )
    pairs = (
        await session.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(Membership.id.in_(ids))
            .order_by(Membership.joined_at.desc().nullslast(), User.full_name)
        )
    ).all() if ids else []
    return MemberPage(
        items=[
            await _member_response(session, membership, user, tenant.organization_id)
            for membership, user in pairs
        ],
        total=total,
        member_count=member_count,
        status_counts=status_counts,
        offset=offset,
        limit=limit,
    )


@router.get("/{organization_id}/users/{membership_id}", response_model=MemberResponse)
async def get_member(
    organization_id: UUID,
    membership_id: UUID,
    tenant: TenantAuthorizationContext = Depends(require_permission("users.read")),
    session: AsyncSession = Depends(get_session),
) -> MemberResponse:
    row = await session.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(
            Membership.id == membership_id,
            Membership.organization_id == tenant.organization_id,
        )
    )
    pair = row.first()
    if pair is None:
        raise HTTPException(status_code=404, detail="Member not found")
    return await _member_response(session, pair[0], pair[1], tenant.organization_id)


@router.post("/{organization_id}/users", response_model=MemberResponse, status_code=201)
async def invite_member(
    organization_id: UUID,
    payload: InviteMemberRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    tenant: TenantAuthorizationContext = Depends(require_permission("users.create")),
    session: AsyncSession = Depends(get_session),
) -> MemberResponse:
    await enforce_auth_rate_limit(request, "organization-invite", 20, 3600, payload.email)
    assignment_values = [(item.role_id, item.branch_id) for item in payload.assignments]
    if len(set(assignment_values)) != len(assignment_values):
        raise HTTPException(status_code=422, detail="Duplicate role assignment")
    roles = await _validate_role_assignments(session, tenant, assignment_values)
    role_by_id = {role.id: role for role in roles}
    organization = await session.get(Organization, tenant.organization_id)
    raw_token = create_opaque_token()
    user: User | None = None
    membership: Membership | None = None
    try:
        async with session.begin_nested():
            user = await session.scalar(
                select(User).where(func.lower(User.email) == payload.email).with_for_update()
            )
            if user is None:
                user = User(
                    full_name=payload.full_name,
                    email=payload.email,
                    password_hash=await hash_password(create_opaque_token()),
                    is_active=False,
                    is_verified=False,
                )
                session.add(user)
                await session.flush()
            elif not user.is_active and user.is_verified:
                raise HTTPException(status_code=409, detail="This account needs reactivation before joining")

            membership = await session.scalar(
                select(Membership)
                .where(
                    Membership.organization_id == tenant.organization_id,
                    Membership.user_id == user.id,
                )
                .with_for_update()
            )
            if membership is not None and membership.status == "active":
                raise HTTPException(status_code=409, detail="This person is already a member")
            if membership is not None and membership.status == "invited":
                raise HTTPException(status_code=409, detail="This person already has a pending invitation")
            if membership is None:
                membership = Membership(
                    organization_id=tenant.organization_id,
                    user_id=user.id,
                    status="invited",
                    joined_at=None,
                )
                session.add(membership)
                await session.flush()
            else:
                membership.status = "invited"
                membership.joined_at = None
                await session.execute(delete(UserRole).where(UserRole.membership_id == membership.id))

            await session.execute(
                update(EmailVerificationToken)
                .where(
                    EmailVerificationToken.membership_id == membership.id,
                    EmailVerificationToken.used_at.is_(None),
                )
                .values(used_at=_now())
            )

            for role_id, branch_id in assignment_values:
                session.add(
                    UserRole(
                        organization_id=tenant.organization_id,
                        membership_id=membership.id,
                        role_id=role_id,
                        branch_id=branch_id,
                    )
                )
            session.add(
                EmailVerificationToken(
                    user_id=user.id,
                    membership_id=membership.id,
                    token_hash=hash_token(raw_token),
                    purpose="verify_email",
                    expires_at=_now() + INVITATION_TTL,
                )
            )
            add_audit_event(
                session,
                request,
                organization_id=tenant.organization_id,
                user_id=tenant.auth.user.id,
                action="member.invited",
                entity_type="membership",
                entity_id=membership.id,
                metadata={"role_ids": [str(role.id) for role in roles]},
            )
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="A member with this email already exists") from None

    background_tasks.add_task(send_invitation_email, payload.email, raw_token, organization.name)
    return await _member_response(session, membership, user, tenant.organization_id)


@router.post("/{organization_id}/users/{membership_id}/resend-invitation", response_model=MessageResponse, status_code=202)
async def resend_invitation(
    organization_id: UUID,
    membership_id: UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    tenant: TenantAuthorizationContext = Depends(require_permission("users.create")),
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await enforce_auth_rate_limit(request, "organization-invite-resend", 10, 3600, str(membership_id))
    raw_token = create_opaque_token()
    async with session.begin_nested():
        membership = await session.scalar(
            select(Membership).where(
                Membership.id == membership_id,
                Membership.organization_id == tenant.organization_id,
                Membership.status == "invited",
            ).with_for_update()
        )
        if membership is None:
            raise HTTPException(status_code=404, detail="Pending invitation not found")
        user = await session.get(User, membership.user_id)
        organization = await session.get(Organization, tenant.organization_id)
        await session.execute(
            update(EmailVerificationToken)
            .where(
                EmailVerificationToken.membership_id == membership.id,
                EmailVerificationToken.used_at.is_(None),
            )
            .values(used_at=_now())
        )
        session.add(EmailVerificationToken(
            user_id=user.id,
            membership_id=membership.id,
            token_hash=hash_token(raw_token),
            purpose="verify_email",
            expires_at=_now() + INVITATION_TTL,
        ))
        add_audit_event(
            session, request,
            organization_id=tenant.organization_id,
            user_id=tenant.auth.user.id,
            action="member.invitation_resent",
            entity_type="membership",
            entity_id=membership.id,
        )
    await session.commit()
    background_tasks.add_task(send_invitation_email, user.email, raw_token, organization.name)
    return MessageResponse(message="Invitation email sent")


@router.put("/{organization_id}/users/{membership_id}/roles", response_model=MemberResponse)
async def replace_member_roles(
    organization_id: UUID,
    membership_id: UUID,
    payload: RoleAssignmentRequest,
    request: Request,
    tenant: TenantAuthorizationContext = Depends(require_permission("users.update")),
    session: AsyncSession = Depends(get_session),
) -> MemberResponse:
    # Only role assignments are used from this shared validation contract.
    assignment_values = [(item.role_id, item.branch_id) for item in payload.assignments]
    if len(set(assignment_values)) != len(assignment_values):
        raise HTTPException(status_code=422, detail="Duplicate role assignment")
    await _validate_role_assignments(session, tenant, assignment_values)
    async with session.begin_nested():
        await session.scalar(
            select(Organization.id)
            .where(Organization.id == tenant.organization_id)
            .with_for_update()
        )
        membership = await session.scalar(
            select(Membership).where(
                Membership.id == membership_id,
                Membership.organization_id == tenant.organization_id,
            ).with_for_update()
        )
        if membership is None:
            raise HTTPException(status_code=404, detail="Member not found")
        if membership.status == "revoked":
            raise HTTPException(status_code=409, detail="A revoked membership cannot be changed")
        await _protect_last_owner_removal(
            session,
            membership,
            {role_id for role_id, _ in assignment_values},
        )
        user = await session.get(User, membership.user_id)
        await session.execute(delete(UserRole).where(UserRole.membership_id == membership.id))
        for role_id, branch_id in assignment_values:
            session.add(UserRole(
                organization_id=tenant.organization_id,
                membership_id=membership.id,
                role_id=role_id,
                branch_id=branch_id,
            ))
        add_audit_event(
            session,
            request,
            organization_id=tenant.organization_id,
            user_id=tenant.auth.user.id,
            action="member.roles_updated",
            entity_type="membership",
            entity_id=membership.id,
            metadata={"role_ids": [str(role_id) for role_id, _ in assignment_values]},
        )
    await session.commit()
    return await _member_response(session, membership, user, tenant.organization_id)


@router.get("/{organization_id}/roles", response_model=list[RoleResponse])
async def list_roles(
    organization_id: UUID,
    tenant: TenantAuthorizationContext = Depends(require_permission("users.create")),
    session: AsyncSession = Depends(get_session),
) -> list[RoleResponse]:
    roles = (
        await session.scalars(
            select(Role).where(Role.organization_id == tenant.organization_id).order_by(Role.is_system_role.desc(), Role.name)
        )
    ).all()
    results: list[RoleResponse] = []
    for role in roles:
        permission_keys = list(
            (
                await session.scalars(
                    select(Permission.key)
                    .join(RolePermission, RolePermission.permission_id == Permission.id)
                    .where(RolePermission.role_id == role.id)
                    .order_by(Permission.key)
                )
            ).all()
        )
        member_count = await session.scalar(
            select(func.count(func.distinct(UserRole.membership_id)))
            .join(Membership, Membership.id == UserRole.membership_id)
            .where(
                UserRole.role_id == role.id,
                Membership.organization_id == role.organization_id,
                Membership.status == "active",
            )
        ) or 0
        results.append(RoleResponse(
            id=role.id,
            name=role.name,
            description=role.description,
            is_system_role=role.is_system_role,
            member_count=member_count,
            permission_keys=permission_keys,
        ))
    return results


@router.get("/{organization_id}/permissions", response_model=list[PermissionResponse])
async def list_permissions(
    organization_id: UUID,
    search: str | None = Query(default=None, max_length=100),
    tenant: TenantAuthorizationContext = Depends(require_permission("settings.manage")),
    session: AsyncSession = Depends(get_session),
) -> list[PermissionResponse]:
    statement = select(Permission).order_by(Permission.key)
    if search:
        pattern = f"%{search.strip()}%"
        statement = statement.where(or_(Permission.key.ilike(pattern), Permission.description.ilike(pattern)))
    values = (await session.scalars(statement)).all()
    return [
        PermissionResponse(
            key=item.key,
            description=item.description,
            category=item.key.split(".", 1)[0].replace("dashboard", "Dashboard").title(),
        )
        for item in values
    ]


async def _resolve_permissions(
    session: AsyncSession,
    tenant: TenantAuthorizationContext,
    permission_keys: list[str],
) -> list[Permission]:
    keys = list(dict.fromkeys(permission_keys))
    permissions = list((await session.scalars(select(Permission).where(Permission.key.in_(keys)))).all()) if keys else []
    if len(permissions) != len(keys):
        raise HTTPException(status_code=422, detail="Unknown permission key")
    actor_permissions = await _actor_permissions(session, tenant)
    if not set(keys).issubset(actor_permissions):
        raise HTTPException(status_code=403, detail="You cannot grant permissions you do not hold")
    return permissions


async def _role_response(session: AsyncSession, role: Role) -> RoleResponse:
    permissions = list((await session.scalars(
        select(Permission.key)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == role.id)
        .order_by(Permission.key)
    )).all())
    members = await session.scalar(
        select(func.count(func.distinct(UserRole.membership_id)))
        .join(Membership, Membership.id == UserRole.membership_id)
        .where(
            UserRole.role_id == role.id,
            Membership.organization_id == role.organization_id,
            Membership.status == "active",
        )
    ) or 0
    return RoleResponse(
        id=role.id,
        name=role.name,
        description=role.description,
        is_system_role=role.is_system_role,
        member_count=members,
        permission_keys=permissions,
    )


@router.post("/{organization_id}/roles", response_model=RoleResponse, status_code=201)
async def create_role(
    organization_id: UUID,
    payload: RoleCreateRequest,
    request: Request,
    tenant: TenantAuthorizationContext = Depends(require_permission("settings.manage")),
    session: AsyncSession = Depends(get_session),
) -> RoleResponse:
    permissions = await _resolve_permissions(session, tenant, payload.permission_keys)
    role = Role(
        organization_id=tenant.organization_id,
        name=payload.name,
        description=payload.description,
        is_system_role=False,
    )
    try:
        async with session.begin_nested():
            session.add(role)
            await session.flush()
            session.add_all([RolePermission(role_id=role.id, permission_id=item.id) for item in permissions])
            add_audit_event(
                session, request,
                organization_id=tenant.organization_id,
                user_id=tenant.auth.user.id,
                action="role.created", entity_type="role", entity_id=role.id,
            )
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="A role with this name already exists") from None
    return await _role_response(session, role)


@router.patch("/{organization_id}/roles/{role_id}", response_model=RoleResponse)
async def update_role(
    organization_id: UUID,
    role_id: UUID,
    payload: RoleUpdateRequest,
    request: Request,
    tenant: TenantAuthorizationContext = Depends(require_permission("settings.manage")),
    session: AsyncSession = Depends(get_session),
) -> RoleResponse:
    role = await session.scalar(select(Role).where(Role.id == role_id, Role.organization_id == tenant.organization_id))
    if role is None:
        raise HTTPException(status_code=404, detail="Role not found")
    if role.is_system_role:
        raise HTTPException(status_code=409, detail="System roles cannot be modified")
    permissions = await _resolve_permissions(session, tenant, payload.permission_keys) if payload.permission_keys is not None else None
    try:
        async with session.begin_nested():
            if payload.name is not None:
                role.name = payload.name
            if payload.description is not None:
                role.description = payload.description
            if permissions is not None:
                await session.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
                session.add_all([RolePermission(role_id=role.id, permission_id=item.id) for item in permissions])
            add_audit_event(
                session, request,
                organization_id=tenant.organization_id,
                user_id=tenant.auth.user.id,
                action="role.updated", entity_type="role", entity_id=role.id,
            )
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="A role with this name already exists") from None
    return await _role_response(session, role)


@router.delete("/{organization_id}/roles/{role_id}", status_code=204)
async def delete_role(
    organization_id: UUID,
    role_id: UUID,
    request: Request,
    response: Response,
    tenant: TenantAuthorizationContext = Depends(require_permission("settings.manage")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    async with session.begin_nested():
        role = await session.scalar(select(Role).where(Role.id == role_id, Role.organization_id == tenant.organization_id).with_for_update())
        if role is None:
            raise HTTPException(status_code=404, detail="Role not found")
        if role.is_system_role:
            raise HTTPException(status_code=409, detail="System roles cannot be deleted")
        assigned = await session.scalar(select(UserRole.id).where(UserRole.role_id == role.id).limit(1))
        if assigned is not None:
            raise HTTPException(status_code=409, detail="Remove this role from members before deleting it")
        await session.delete(role)
        add_audit_event(
            session, request,
            organization_id=tenant.organization_id,
            user_id=tenant.auth.user.id,
            action="role.deleted", entity_type="role", entity_id=role.id,
        )
    await session.commit()
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/{organization_id}/settings", response_model=OrganizationResponse)
async def get_organization(
    organization_id: UUID,
    tenant: TenantAuthorizationContext = Depends(require_permission("settings.manage")),
    session: AsyncSession = Depends(get_session),
) -> Organization:
    organization = await session.get(Organization, tenant.organization_id)
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return organization


@router.patch("/{organization_id}/settings", response_model=OrganizationResponse)
async def update_organization(
    organization_id: UUID,
    payload: OrganizationUpdateRequest,
    request: Request,
    tenant: TenantAuthorizationContext = Depends(require_permission("settings.manage")),
    session: AsyncSession = Depends(get_session),
) -> Organization:
    async with session.begin_nested():
        organization = await session.scalar(
            select(Organization).where(Organization.id == tenant.organization_id).with_for_update()
        )
        if organization is None:
            raise HTTPException(status_code=404, detail="Organization not found")
        organization.name = payload.name
        organization.email = str(payload.email) if payload.email else None
        organization.phone = payload.phone
        organization.address = payload.address
        organization.logo_url = str(payload.logo_url) if payload.logo_url else None
        organization.currency = payload.currency
        organization.timezone = payload.timezone
        add_audit_event(
            session, request,
            organization_id=tenant.organization_id,
            user_id=tenant.auth.user.id,
            action="organization.updated", entity_type="organization", entity_id=organization.id,
        )
    await session.commit()
    return organization


@router.get("/{organization_id}/branches", response_model=list[BranchResponse])
async def list_branches(
    organization_id: UUID,
    auth: AuthContext = Depends(get_auth_context),
    session: AsyncSession = Depends(get_session),
) -> list[Branch]:
    membership = await session.scalar(select(Membership).where(
        Membership.organization_id == organization_id,
        Membership.user_id == auth.user.id,
        Membership.status == "active",
    ))
    active_org = await session.scalar(select(Organization.is_active).where(Organization.id == organization_id))
    if membership is None or active_org is not True:
        raise HTTPException(status_code=403, detail="Active organization membership required")
    accessible_role_ids = select(Role.id).join(
        RolePermission, RolePermission.role_id == Role.id
    ).where(Role.organization_id == organization_id)
    has_global_access = await session.scalar(select(UserRole.id).where(
        UserRole.membership_id == membership.id,
        UserRole.organization_id == organization_id,
        UserRole.branch_id.is_(None),
        UserRole.role_id.in_(accessible_role_ids),
    ).limit(1))
    branch_statement = select(Branch).where(Branch.organization_id == organization_id)
    if has_global_access is None:
        allowed_branches = select(UserRole.branch_id).where(
            UserRole.membership_id == membership.id,
            UserRole.organization_id == organization_id,
            UserRole.branch_id.is_not(None),
            UserRole.role_id.in_(accessible_role_ids),
        ).distinct()
        branch_statement = branch_statement.where(
            Branch.id.in_(allowed_branches), Branch.is_active.is_(True)
        )
    return list((await session.scalars(branch_statement.order_by(Branch.name))).all())


@router.post("/{organization_id}/branches", response_model=BranchResponse, status_code=201)
async def create_branch(
    organization_id: UUID,
    payload: BranchCreateRequest,
    request: Request,
    tenant: TenantAuthorizationContext = Depends(require_permission("settings.manage")),
    session: AsyncSession = Depends(get_session),
) -> Branch:
    branch = Branch(
        organization_id=tenant.organization_id,
        name=payload.name,
        code=payload.code,
        address=payload.address,
        phone=payload.phone,
    )
    try:
        async with session.begin_nested():
            session.add(branch)
            await session.flush()
            add_audit_event(
                session, request,
                organization_id=tenant.organization_id,
                user_id=tenant.auth.user.id,
                action="branch.created", entity_type="branch", entity_id=branch.id,
            )
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Branch name or code is already in use") from None
    return branch


@router.patch("/{organization_id}/branches/{branch_id}", response_model=BranchResponse)
async def update_branch(
    organization_id: UUID,
    branch_id: UUID,
    payload: BranchUpdateRequest,
    request: Request,
    tenant: TenantAuthorizationContext = Depends(require_permission("settings.manage")),
    session: AsyncSession = Depends(get_session),
) -> Branch:
    try:
        async with session.begin_nested():
            branch = await session.scalar(
                select(Branch).where(
                    Branch.id == branch_id,
                    Branch.organization_id == tenant.organization_id,
                ).with_for_update()
            )
            if branch is None:
                raise HTTPException(status_code=404, detail="Branch not found")
            branch.name = payload.name
            branch.code = payload.code
            branch.address = payload.address
            branch.phone = payload.phone
            branch.is_active = payload.is_active
            add_audit_event(
                session, request,
                organization_id=tenant.organization_id,
                user_id=tenant.auth.user.id,
                action="branch.updated", entity_type="branch", entity_id=branch.id,
            )
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Branch name or code is already in use") from None
    return branch


@router.get("/{organization_id}/audit-logs", response_model=AuditLogPage)
async def list_audit_logs(
    organization_id: UUID,
    search: str | None = Query(default=None, max_length=160),
    start: datetime | None = None,
    end: datetime | None = None,
    user_id: UUID | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=MAX_PAGE_SIZE),
    tenant: TenantAuthorizationContext = Depends(require_permission("settings.manage")),
    session: AsyncSession = Depends(get_session),
) -> AuditLogPage:
    if start and end and start > end:
        raise HTTPException(status_code=422, detail="Start date must precede end date")
    return await _audit_page(
        session,
        tenant.organization_id,
        offset=offset,
        limit=limit,
        search=search,
        start=start,
        end=end,
        user_id=user_id,
    )


@router.get("/{organization_id}/users/{membership_id}/activity", response_model=AuditLogPage)
async def member_activity(
    organization_id: UUID,
    membership_id: UUID,
    branch_id: UUID | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=MAX_PAGE_SIZE),
    tenant: TenantAuthorizationContext = Depends(require_permission("users.read")),
    session: AsyncSession = Depends(get_session),
) -> AuditLogPage:
    membership = await session.scalar(
        select(Membership).where(
            Membership.id == membership_id,
            Membership.organization_id == tenant.organization_id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="Member not found")
    if branch_id is not None:
        branch_membership = await session.scalar(
            select(UserRole.id).where(
                UserRole.organization_id == tenant.organization_id,
                UserRole.membership_id == membership.id,
                or_(UserRole.branch_id.is_(None), UserRole.branch_id == branch_id),
            ).limit(1)
        )
        if branch_membership is None:
            raise HTTPException(status_code=404, detail="Member not found")
    return await _audit_page(
        session, tenant.organization_id, offset=offset, limit=limit, user_id=membership.user_id
    )
