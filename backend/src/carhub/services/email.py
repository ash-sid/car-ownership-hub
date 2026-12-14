"""Sending email over SMTP."""

import smtplib
import ssl
from email.message import EmailMessage
from typing import Protocol

from carhub.config import Settings, get_settings


class EmailSender(Protocol):
    def send(self, message: EmailMessage) -> None: ...


class SmtpEmailSender:
    """Sends each message on a fresh SMTP connection.

    Alert volume is low, so a connection per message keeps things simple and avoids
    holding a connection the server may drop while the worker is idle.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def send(self, message: EmailMessage) -> None:
        s = self._settings
        if "From" not in message:
            message["From"] = s.mail_from
        smtp: smtplib.SMTP
        if s.smtp_security == "ssl":
            smtp = smtplib.SMTP_SSL(
                s.smtp_host,
                s.smtp_port,
                timeout=s.smtp_timeout_seconds,
                context=ssl.create_default_context(),
            )
        else:
            smtp = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds)
        with smtp:
            if s.smtp_security == "starttls":
                smtp.starttls(context=ssl.create_default_context())
            if s.smtp_username and s.smtp_password:
                smtp.login(s.smtp_username, s.smtp_password.get_secret_value())
            smtp.send_message(message)
