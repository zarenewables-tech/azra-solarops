"""Outbound email. Local development uses Mailpit (docker compose); tests use the memory outbox.

Email bodies contain one-time links. Never log the body or the link.
"""

from __future__ import annotations

import logging
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage

from azra_api.core.config import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OutgoingEmail:
    to: str
    subject: str
    text: str


@dataclass
class Mailer:
    settings: Settings
    outbox: list[OutgoingEmail] = field(default_factory=list)

    def send(self, email: OutgoingEmail) -> bool:
        """Send and return True on success. Failures are logged, never raised to the caller."""
        backend = self.settings.mail_backend
        if backend == "disabled":
            logger.info("email not sent: MAIL_BACKEND=disabled")
            return False
        if backend == "memory":
            self.outbox.append(email)
            return True
        return self._send_smtp(email)

    def _send_smtp(self, email: OutgoingEmail) -> bool:
        s = self.settings
        message = EmailMessage()
        message["From"] = s.mail_from
        message["To"] = email.to
        message["Subject"] = email.subject
        message.set_content(email.text)
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as smtp:
                if s.smtp_starttls:
                    smtp.starttls()
                password = s.smtp_password.get_secret_value() if s.smtp_password else ""
                if s.smtp_username and password:
                    smtp.login(s.smtp_username, password)
                smtp.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            logger.warning("email send failed (%s)", type(exc).__name__)
            return False
        return True
