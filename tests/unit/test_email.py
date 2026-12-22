from __future__ import annotations

import smtplib
from email.message import EmailMessage

import pytest
from pydantic import SecretStr, ValidationError

import app.services.email as email_service
from app.core.config import Settings
from app.core.exceptions import ExternalProviderError


class SMTPStub:
    def __init__(self) -> None:
        self.started_tls = False
        self.credentials: tuple[str, str] | None = None
        self.message: EmailMessage | None = None

    def __enter__(self) -> SMTPStub:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        del exc_type, exc_value, traceback
        return False

    def starttls(self, *, context) -> None:
        self.started_tls = context is not None

    def login(self, username: str, password: str) -> None:
        self.credentials = (username, password)

    def send_message(self, message: EmailMessage) -> None:
        self.message = message


@pytest.mark.asyncio
async def test_smtp_email_uses_tls_and_configured_credentials(monkeypatch):
    settings = Settings(
        email_provider="smtp",
        email_from="support@example.test",
        email_smtp_host="smtp.example.test",
        email_smtp_username="smtp-user",
        email_smtp_password=SecretStr("smtp-password"),
    )
    smtp = SMTPStub()
    monkeypatch.setattr(email_service, "get_settings", lambda: settings)
    def smtp_factory(host: str, port: int, timeout: float) -> SMTPStub:
        assert host == "smtp.example.test"
        assert port == 587
        assert timeout == 10
        return smtp

    monkeypatch.setattr(email_service.smtplib, "SMTP", smtp_factory)

    sent = await email_service.send_email(
        to="user@example.test",
        subject="Reset password",
        body="Your one-time reset token is: test-token",
    )

    assert sent is True
    assert smtp.started_tls is True
    assert smtp.credentials == ("smtp-user", "smtp-password")
    assert smtp.message is not None
    assert smtp.message["To"] == "user@example.test"
    assert "test-token" in smtp.message.get_content()


def test_smtp_settings_require_host_and_complete_authentication():
    with pytest.raises(ValidationError, match="EMAIL_SMTP_HOST"):
        Settings(email_provider="smtp")

    with pytest.raises(ValidationError, match="must be configured together"):
        Settings(
            email_provider="smtp",
            email_smtp_host="smtp.example.test",
            email_smtp_username="smtp-user",
        )


@pytest.mark.asyncio
async def test_smtp_transport_failure_is_reported(monkeypatch):
    settings = Settings(email_provider="smtp", email_smtp_host="smtp.example.test")
    monkeypatch.setattr(email_service, "get_settings", lambda: settings)

    def fail_to_connect(host: str, port: int, timeout: float) -> SMTPStub:
        del host, port, timeout
        raise smtplib.SMTPConnectError(421, b"temporary failure")

    monkeypatch.setattr(email_service.smtplib, "SMTP", fail_to_connect)

    with pytest.raises(ExternalProviderError) as exc:
        await email_service.send_email(
            to="user@example.test",
            subject="Reset password",
            body="One-time token",
        )
    assert exc.value.code == "EMAIL_DELIVERY_FAILED"
