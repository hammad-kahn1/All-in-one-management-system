"""SMTP delivery for verification, activation, and password-reset links."""

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import quote

from app.core.config import settings

logger = logging.getLogger(__name__)


def _is_smtp_configured() -> bool:
    """Check if SMTP is properly configured for sending emails."""
    return bool(settings.smtp_host and settings.smtp_port)


def _send_message(message: EmailMessage) -> None:
    """Send an email message via SMTP with proper error handling."""
    if not _is_smtp_configured():
        raise RuntimeError("SMTP is not configured. Set SMTP_HOST and SMTP_PORT in .env.")

    smtp_host = settings.smtp_host
    smtp_port = settings.smtp_port
    smtp_username = settings.smtp_username
    smtp_password = settings.smtp_password
    smtp_starttls = settings.smtp_starttls

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as smtp:
            if smtp_starttls:
                smtp.starttls(context=ssl.create_default_context())
            if smtp_username and smtp_password is not None:
                smtp.login(smtp_username, smtp_password.get_secret_value() if hasattr(smtp_password, 'get_secret_value') else str(smtp_password))
            smtp.send_message(message)
    except smtplib.SMTPAuthenticationError as e:
        logger.error("SMTP authentication failed. Check SMTP_USERNAME and SMTP_PASSWORD.")
        raise
    except smtplib.SMTPException as e:
        logger.error("SMTP error occurred: %s", str(e)[:200])
        raise
    except Exception as e:
        logger.error("Unexpected error during email delivery: %s", str(e)[:200])
        raise


async def _deliver(recipient: str, subject: str, body: str) -> None:
    """Deliver an email to a recipient asynchronously."""
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.auth_email_from
    message["To"] = recipient
    message.set_content(body)
    try:
        await asyncio.to_thread(_send_message, message)
    except RuntimeError as e:
        # Re-raise configuration errors (SMTP not configured)
        raise
    except Exception as exc:
        # Log and re-raise delivery errors
        logger.warning("Email delivery failed to %s: %s", recipient, str(exc)[:200])
        raise


async def send_verification_email(recipient: str, raw_token: str) -> None:
    """Send a verification email to a new user."""
    link = f"{settings.frontend_url.rstrip('/')}/verify-email?token={quote(raw_token)}"
    await _deliver(
        recipient,
        "Verify your BizFlow ERP email",
        f"Use this link to verify your email address. It expires in 24 hours:\n\n{link}\n",
    )


async def send_activation_email(recipient: str, raw_token: str) -> None:
    """Send an activation email to reactivate a deactivated account."""
    link = f"{settings.frontend_url.rstrip('/')}/verify-email?token={quote(raw_token)}"
    await _deliver(
        recipient,
        "Reactivate your BizFlow ERP account",
        f"Use this link to reactivate your account. It expires in 30 minutes:\n\n{link}\n",
    )


async def send_invitation_email(recipient: str, raw_token: str, organization_name: str) -> None:
    """Send an invitation email to join an organization."""
    link = f"{settings.frontend_url.rstrip('/')}/accept-invite?token={quote(raw_token)}"
    await _deliver(
        recipient,
        f"Invitation to join {organization_name} on BizFlow ERP",
        f"You have been invited to join {organization_name}. Accept your invitation here:\n\n{link}\n",
    )


async def send_password_reset_email(recipient: str, raw_token: str) -> None:
    """Send a password reset email to a user who forgot their password."""
    link = f"{settings.frontend_url.rstrip('/')}/reset-password?token={quote(raw_token)}"
    await _deliver(
        recipient,
        "Reset your BizFlow ERP password",
        f"Use this link to reset your password. It expires in 30 minutes:\n\n{link}\n",
    )


async def send_sales_document_email(recipient: str, subject: str, body: str) -> None:
    """Deliver a sales document message through the configured SMTP provider."""
    if not _is_smtp_configured():
        raise RuntimeError("SMTP is not configured. Set SMTP_HOST and SMTP_PORT in .env.")
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.auth_email_from
    message["To"] = recipient
    message.set_content(body)
    try:
        await asyncio.to_thread(_send_message, message)
    except Exception as exc:
        logger.warning("Sales document email failed (%s).", str(exc)[:200])
        raise RuntimeError("Sales document email could not be delivered") from exc
