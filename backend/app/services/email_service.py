"""Optional SMTP email delivery for password reset flows."""

import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def send_password_reset_email(to_email: str, reset_url: str) -> bool:
    """Send password reset email via configured SMTP server.

    Returns True when dispatched via SMTP, False when SMTP is not configured.
    In development mode with SMTP unconfigured, prints the reset URL to server
    logs only (never exposed in HTTP API responses).
    """
    settings = get_settings()
    if not settings.smtp_configured:
        if settings.environment in {"development", "test"}:
            logger.warning(
                "SMTP not configured (set SMTP_HOST and SMTP_FROM_EMAIL for real emails). "
                "[DEV ONLY] Password reset URL for %s: %s",
                to_email,
                reset_url,
            )
        else:
            logger.warning(
                "SMTP is not configured in %s environment; password reset email could not be sent.",
                settings.environment,
            )
        return False

    msg = EmailMessage()
    msg["Subject"] = f"Reset your {settings.app_name} password"
    msg["From"] = settings.smtp_from_email
    msg["To"] = to_email
    msg.set_content(
        f"Hi,\n\n"
        f"We received a request to reset your {settings.app_name} password.\n"
        f"Click the link below within {settings.password_reset_ttl_minutes} minutes:\n\n"
        f"{reset_url}\n\n"
        f"If you did not request this, you can safely ignore this email.\n"
    )

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
        if settings.smtp_use_tls:
            server.starttls()
        if settings.smtp_username and settings.smtp_password:
            server.login(settings.smtp_username, settings.smtp_password)
        server.send_message(msg)
    return True
