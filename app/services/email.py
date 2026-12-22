from __future__ import annotations

import asyncio
import smtplib
import ssl
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.message import EmailMessage

from app.core.config import Settings, get_settings
from app.core.exceptions import ExternalProviderError, IntegrationNotConfiguredError
from app.core.logging import get_logger

logger = get_logger("email")


@dataclass
class CapturedEmail:
    to: str
    subject: str
    body: str
    token_hint: str | None = None
    sent_at: datetime = field(default_factory=lambda: datetime.now(UTC))


# Development-only in-memory capture mailbox (blocked in production by Settings validator)
_dev_outbox: list[CapturedEmail] = []


def get_dev_outbox() -> list[CapturedEmail]:
    return list(_dev_outbox)


def clear_dev_outbox() -> None:
    _dev_outbox.clear()


def _send_smtp_email(settings: Settings, to: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    host = settings.email_smtp_host
    if not host:
        raise IntegrationNotConfiguredError("SMTP email provider")

    context = ssl.create_default_context()
    if settings.email_smtp_use_ssl:
        with smtplib.SMTP_SSL(
            host,
            settings.email_smtp_port,
            timeout=settings.email_smtp_timeout_seconds,
            context=context,
        ) as server:
            _send_smtp_message(server, settings, message)
    else:
        with smtplib.SMTP(
            host,
            settings.email_smtp_port,
            timeout=settings.email_smtp_timeout_seconds,
        ) as server:
            if settings.email_smtp_use_tls:
                server.starttls(context=context)
            _send_smtp_message(server, settings, message)


def _send_smtp_message(
    server: smtplib.SMTP | smtplib.SMTP_SSL,
    settings: Settings,
    message: EmailMessage,
) -> None:
    if settings.email_smtp_username and settings.email_smtp_password:
        server.login(
            settings.email_smtp_username,
            settings.email_smtp_password.get_secret_value(),
        )
    server.send_message(message)


async def send_email(
    to: str,
    subject: str,
    body: str,
    token_hint: str | None = None,
) -> bool:
    settings = get_settings()
    provider = settings.email_provider.lower()

    if provider == "dev_capture":
        if settings.is_production:
            raise IntegrationNotConfiguredError(
                "Email provider",
                message="dev_capture email provider is forbidden in production.",
            )
        _dev_outbox.append(CapturedEmail(to=to, subject=subject, body=body, token_hint=token_hint))
        logger.info("email_captured_dev", recipient=to, subject=subject)
        return True

    if provider == "smtp":
        try:
            await asyncio.to_thread(_send_smtp_email, settings, to, subject, body)
        except (OSError, smtplib.SMTPException) as exc:
            logger.error("email_delivery_failed", provider="smtp", error=type(exc).__name__)
            raise ExternalProviderError(
                "Email delivery failed.",
                code="EMAIL_DELIVERY_FAILED",
            ) from exc
        logger.info("email_delivered", provider="smtp")
        return True

    if not settings.email_api_key:
        raise IntegrationNotConfiguredError(
            f"Email provider ({provider})",
            message=f"EMAIL_API_KEY is required for provider '{provider}'.",
        )
    raise IntegrationNotConfiguredError(
        f"Email provider ({provider})",
        message=f"Live adapter for '{provider}' requires configured credentials.",
    )
