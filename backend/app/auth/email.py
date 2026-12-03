"""SMTP delivery for verification, activation, and password-reset links."""

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import quote

from app.core.config import settings

logger = logging.getLogger(__name__)


def _send_message(message: EmailMessage) -> None:
    if not settings.smtp_host:
        raise RuntimeError("SMTP_HOST is not configured")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        if settings.smtp_starttls:
            smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_username:
            smtp.login(
                settings.smtp_username,
                settings.smtp_password.get_secret_value() if settings.smtp_password else "",
            )
        smtp.send_message(message)


async def _deliver(recipient: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.auth_email_from
    message["To"] = recipient
    message.set_content(body)
    try:
        await asyncio.to_thread(_send_message, message)
    except Exception as exc:
        # Never log a verification/reset URL or its bearer token.
        logger.warning("Authentication email delivery failed (%s).", type(exc).__name__)


async def send_verification_email(recipient: str, raw_token: str) -> None:
    link = f"{settings.frontend_url.rstrip('/')}/verify-email?token={quote(raw_token)}"
    await _deliver(
        recipient,
        "Verify your BizFlow ERP email",
        f"Use this link to verify your email address. It expires in 24 hours:\n\n{link}\n",
    )


async def send_activation_email(recipient: str, raw_token: str) -> None:
    link = f"{settings.frontend_url.rstrip('/')}/verify-email?token={quote(raw_token)}"
    await _deliver(
        recipient,
        "Reactivate your BizFlow ERP account",
        f"Use this link to reactivate your account. It expires in 30 minutes:\n\n{link}\n",
    )


async def send_invitation_email(recipient: str, raw_token: str, organization_name: str) -> None:
    link = f"{settings.frontend_url.rstrip('/')}/accept-invite?token={quote(raw_token)}"
    await _deliver(
        recipient,
        f"Invitation to join {organization_name} on BizFlow ERP",
        f"You have been invited to join {organization_name}. Accept your invitation here:\n\n{link}\n",
    )


async def send_password_reset_email(recipient: str, raw_token: str) -> None:
    link = f"{settings.frontend_url.rstrip('/')}/reset-password?token={quote(raw_token)}"
    await _deliver(
        recipient,
        "Reset your BizFlow ERP password",
        f"Use this link to reset your password. It expires in 30 minutes:\n\n{link}\n",
    )


async def send_sales_document_email(recipient: str, subject: str, body: str) -> None:
    """Deliver a sales document message through the configured SMTP provider."""
    if not settings.smtp_host:
        raise RuntimeError("SMTP_HOST is not configured")
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.auth_email_from
    message["To"] = recipient
    message.set_content(body)
    try:
        await asyncio.to_thread(_send_message, message)
    except Exception as exc:
        logger.warning("Sales document email failed (%s).", type(exc).__name__)
        raise RuntimeError("Sales document email could not be delivered") from None
