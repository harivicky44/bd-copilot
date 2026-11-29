"""Provider-neutral SMTP transport for transactional email."""

from __future__ import annotations

import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr
from typing import Any

from backend.app.config import settings
from backend.app.email.templates import EmailContent


class EmailConfigurationError(RuntimeError):
    pass


class EmailTransportError(RuntimeError):
    def __init__(self, category: str, *, retryable: bool = True):
        super().__init__(category)
        self.category = category
        self.retryable = retryable


@dataclass
class SMTPConfig:
    host: str
    port: int
    username: str
    password: str
    security: str
    timeout_seconds: int
    from_address: str
    from_name: str

    @classmethod
    def from_settings(cls) -> "SMTPConfig":
        return cls(
            host=settings.SMTP_HOST.strip(),
            port=int(settings.SMTP_PORT),
            username=settings.SMTP_USERNAME.strip(),
            password=settings.SMTP_PASSWORD,
            security=settings.SMTP_SECURITY,
            timeout_seconds=max(1, int(settings.SMTP_TIMEOUT_SECONDS)),
            from_address=settings.EMAIL_FROM_ADDRESS.strip(),
            from_name=settings.EMAIL_FROM_NAME.strip() or "BD_Copilot",
        )

    def validate(self) -> None:
        if not self.host:
            raise EmailConfigurationError("SMTP_HOST is not configured.")
        if not self.from_address:
            raise EmailConfigurationError("EMAIL_FROM_ADDRESS is not configured.")
        if self.security not in {"starttls", "ssl", "none"}:
            raise EmailConfigurationError("SMTP_SECURITY is invalid.")
        if self.security == "none" and settings.is_production:
            raise EmailConfigurationError(
                "Plaintext SMTP is not allowed in production."
            )
        if self.username and not self.password:
            raise EmailConfigurationError(
                "SMTP_PASSWORD is required when SMTP_USERNAME is configured."
            )


class SMTPEmailTransport:
    """Send one message using the configured SMTP adapter."""

    def __init__(self, config: SMTPConfig | None = None):
        self.config = config or SMTPConfig.from_settings()
        self.config.validate()

    def _message(self, recipient: str, content: EmailContent):
        message = EmailMessage()
        message["Subject"] = content.subject
        message["From"] = formataddr(
            (self.config.from_name, self.config.from_address)
        )
        message["To"] = recipient
        message.set_content(content.text)
        message.add_alternative(content.html, subtype="html")
        return message

    def send(self, recipient: str, content: EmailContent) -> None:
        context = ssl.create_default_context()
        message = self._message(recipient, content)
        try:
            if self.config.security == "ssl":
                client: Any = smtplib.SMTP_SSL(
                    self.config.host,
                    self.config.port,
                    timeout=self.config.timeout_seconds,
                    context=context,
                )
            else:
                client = smtplib.SMTP(
                    self.config.host,
                    self.config.port,
                    timeout=self.config.timeout_seconds,
                )
            try:
                if self.config.security == "starttls":
                    client.ehlo()
                    client.starttls(context=context)
                    client.ehlo()
                if self.config.username:
                    client.login(self.config.username, self.config.password)
                client.send_message(message)
            finally:
                try:
                    client.quit()
                except Exception:
                    client.close()
        except smtplib.SMTPAuthenticationError as exc:
            raise EmailTransportError("smtp_auth", retryable=False) from exc
        except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused) as exc:
            raise EmailTransportError("smtp_rejected", retryable=False) from exc
        except (TimeoutError, smtplib.SMTPServerDisconnected) as exc:
            raise EmailTransportError("smtp_timeout", retryable=True) from exc
        except smtplib.SMTPConnectError as exc:
            raise EmailTransportError("smtp_connect", retryable=True) from exc
        except (OSError, smtplib.SMTPException) as exc:
            raise EmailTransportError("smtp_transport", retryable=True) from exc


def build_email_transport() -> SMTPEmailTransport:
    if not settings.EMAIL_DELIVERY_ENABLED:
        raise EmailConfigurationError("Email delivery is disabled.")
    return SMTPEmailTransport()
