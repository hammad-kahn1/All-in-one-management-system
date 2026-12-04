"""Tenant-scoped notifications and alerts system."""

import uuid
from datetime import datetime, date
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    func,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from sqlalchemy.orm import Mapped, mapped_column

NOTIFICATION_JSON = JSON().with_variant(JSONB, "postgresql")


class Notification(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """In-app notifications for users with read/unread status and categories."""

    __tablename__ = "hr_notifications"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_notifications_id_organization"),
        UniqueConstraint("organization_id", "key", name="uq_notifications_org_key"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(String(40), nullable=False, default="info")
    relates_to: Mapped[str | None] = mapped_column(String(40))
    related_id: Mapped[uuid.UUID | None] = mapped_column()
    action_url: Mapped[str | None] = mapped_column(String(200))
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[date | None] = mapped_column(Date)
    payload: Mapped[dict] = mapped_column(NOTIFICATION_JSON, nullable=False, default=dict, server_default="{}")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class LowStockAlert(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Low-stock alerts for inventory items."""

    __tablename__ = "hr_low_stock_alerts"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_low_stock_alerts_id_org"),
        UniqueConstraint("organization_id", "item_id", name="uq_low_stock_alerts_org_item"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["branch_id", "organization_id"],
                             ["branches.id", "branches.organization_id"],
                             ondelete="RESTRICT"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    item_id: Mapped[uuid.UUID] = mapped_column()
    current_stock: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    minimum_stock: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    alert_threshold: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    alert_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    is_resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    payload: Mapped[dict] = mapped_column(NOTIFICATION_JSON, nullable=False, default=dict, server_default="{}")


class NotificationPreference(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """User notification preferences by category and channel."""

    __tablename__ = "hr_notification_preferences"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_notification_preferences_id_org"),
        UniqueConstraint("organization_id", "user_id", "category", name="uq_notification_org_user_category"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    email_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    in_app_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    low_stock_alerts: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    payment_reminders: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    overdue_invoice_alerts: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    leave_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    payroll_notifications: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    system_notifications: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class NotificationHistory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """History of notification actions for audit and analysis."""

    __tablename__ = "hr_notification_history"
    __table_args__ = (
        ForeignKeyConstraint(["notification_id", "organization_id"],
                             ["hr_notifications.id", "hr_notifications.organization_id"],
                             ondelete="RESTRICT"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    notification_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column()
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    old_status: Mapped[bool | None] = mapped_column(Boolean)
    new_status: Mapped[bool | None] = mapped_column(Boolean)
    ip_address: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())