"""Validated inputs for notifications and alerts."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from pydantic import BaseModel, Field, model_validator


class NotificationInput(BaseModel):
    key: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1)
    type: str = Field(default="info", max_length=40)
    relates_to: str | None = Field(default=None, max_length=40)
    related_id: UUID | None = Field(default=None, ge=0)
    action_url: str | None = Field(default=None, max_length=200)


class MarkReadInput(BaseModel):
    notification_id: UUID = Field(..., ge=0, description="ID of the notification to mark as read")


class NotificationPreferenceInput(BaseModel):
    category: str = Field(min_length=1, max_length=40)
    email_enabled: bool = True
    in_app_enabled: bool = True
    low_stock_alerts: bool = True
    payment_reminders: bool = True
    overdue_invoice_alerts: bool = True
    leave_approval: bool = True
    payroll_notifications: bool = True
    system_notifications: bool = True


class LowStockAlertInput(BaseModel):
    item_id: UUID = Field(..., ge=0, description="ID of the inventory item")
    branch_id: UUID | None = Field(default=None, ge=0, description="Branch ID")
    current_stock: Decimal = Field(..., ge=0, description="Current stock quantity")
    minimum_stock: Decimal = Field(..., ge=0, description="Minimum stock threshold")
    alert_threshold: Decimal = Field(default=0, ge=0, description="Alert trigger threshold")


class LowStockAlertStatusInput(BaseModel):
    status: str = Field(..., description="Resolution status: 'resolved' or 'reopened'")


class NotificationSummaryInput(BaseModel):
    """Input for triggering notifications from backend."""
    notification_type: str = Field(..., description="Type: 'overdue_invoice', 'payment_reminder', 'low_stock'")
    entity_id: UUID = Field(..., ge=0, description="Entity ID (invoice, item, etc.)")