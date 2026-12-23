"""Sends anomaly alerts by email and, when switched on, by WhatsApp (through pywa).

In test mode (the default) nothing leaves the computer: each message is written
to the alert log with the status "test". Settings come from the .env file.
"""
from __future__ import annotations

import os
import re
import smtplib
import ssl
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

import httpx
from dotenv import dotenv_values
from pywa import WhatsApp
from pywa.errors import ServiceUnavailable, ThrottlingError, UnknownError, WhatsAppError
from pywa.types.templates import BodyText, TemplateLanguage

from database.db_manager import DatabaseManager
from utils.constants import PROJECT_ROOT, TIMESTAMP_FORMAT

ENV_FILE = PROJECT_ROOT / ".env"
TIMEOUT_SECONDS = 15
ATTEMPTS = 3
TEMPLATE_TEXT_LIMIT = 700  # keeps the filled template inside WhatsApp's 1024 characters


def _split(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


@dataclass(frozen=True)
class AlertSettings:
    mode: str = "test"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = field(default="", repr=False)
    email_to: tuple[str, ...] = ()
    whatsapp_on: bool = False
    whatsapp_phone_id: str = ""
    whatsapp_token: str = field(default="", repr=False)
    whatsapp_template: str = ""
    whatsapp_language: str = "en"
    whatsapp_to: tuple[str, ...] = ()
    quiet_hours: float = 24.0
    max_per_hour: int = 20

    @classmethod
    def load(cls, env_file: Path | None = None) -> "AlertSettings":
        values = {k: v or "" for k, v in dotenv_values(env_file or ENV_FILE).items()}
        # A variable set in the terminal wins over the file.
        get = lambda name, default="": (os.environ.get(name) or values.get(name) or default).strip()
        host, password = get("SMTP_HOST"), get("SMTP_PASSWORD")
        if host == "smtp.gmail.com":
            password = password.replace(" ", "")  # Google shows app passwords in groups of four
        return cls(
            # Anything other than exactly "live" sends nothing.
            mode="live" if get("ALERT_MODE").lower() == "live" else "test",
            smtp_host=host,
            smtp_port=int(get("SMTP_PORT", "587")),
            smtp_user=get("SMTP_USER"),
            smtp_password=password,
            email_to=tuple(_split(get("ALERT_EMAIL_TO"))),
            whatsapp_on=get("WHATSAPP_ENABLED").lower() in ("yes", "true", "on", "1"),
            whatsapp_phone_id=get("WHATSAPP_PHONE_ID"),
            whatsapp_token=get("WHATSAPP_TOKEN"),
            whatsapp_template=get("WHATSAPP_TEMPLATE"),
            whatsapp_language=get("WHATSAPP_TEMPLATE_LANGUAGE", "en"),
            whatsapp_to=tuple(_split(get("ALERT_WHATSAPP_TO"))),
            quiet_hours=float(get("ALERT_QUIET_HOURS", "24")),
            max_per_hour=int(get("ALERT_MAX_PER_HOUR", "20")),
        )

    @property
    def email_missing(self) -> list[str]:
        needed = {
            "SMTP_HOST": self.smtp_host,
            "SMTP_USER": self.smtp_user,
            "SMTP_PASSWORD": self.smtp_password,
            "ALERT_EMAIL_TO": self.email_to,
        }
        return [name for name, value in needed.items() if not value]

    @property
    def whatsapp_missing(self) -> list[str]:
        needed = {
            "WHATSAPP_PHONE_ID": self.whatsapp_phone_id,
            "WHATSAPP_TOKEN": self.whatsapp_token,
            "ALERT_WHATSAPP_TO": self.whatsapp_to,
        }
        return [name for name, value in needed.items() if not value]


WHATSAPP_HINTS = {
    190: "The token is wrong or has expired. Put a new one in WHATSAPP_TOKEN.",
    131030: "Add this phone to the allowed recipients of your test number in the Meta app.",
    131047: "This phone has not written to you in 24 hours, so a template is needed.",
    132000: "The template must have exactly two variables, {{1}} and {{2}}.",
    132001: "Check the template's name, language and approval in WhatsApp Manager.",
}


class PermanentError(Exception):
    """A failure that trying again cannot fix, such as a wrong password."""


def send_email(settings: AlertSettings, recipient: str, subject: str, body: str) -> str:
    message = EmailMessage()
    message["From"] = settings.smtp_user
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    context = ssl.create_default_context()
    try:
        if settings.smtp_port == 465:
            server = smtplib.SMTP_SSL(
                settings.smtp_host, 465, timeout=TIMEOUT_SECONDS, context=context
            )
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS)
        with server:
            if settings.smtp_port != 465:
                server.starttls(context=context)
            server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(message)
    except smtplib.SMTPAuthenticationError as error:
        raise PermanentError(
            "The email account refused the sign-in. Gmail needs an app password."
        ) from error
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPNotSupportedError) as error:
        raise PermanentError(f"The email server refused the message: {error}") from error
    return "Accepted by the email server"


def _http_client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT_SECONDS)


def send_whatsapp(settings: AlertSettings, recipient: str, subject: str, body: str) -> str:
    """Uses the approved template when one is set, and plain text otherwise.

    WhatsApp reports a closed 24-hour window only later, through a webhook, so plain
    text can be accepted here and never arrive. That is why a template always wins.
    """
    number = re.sub(r"[\s()+-]", "", recipient)
    if not number.isdigit():
        raise PermanentError(f"{recipient} is not a phone number with country code.")
    template = settings.whatsapp_template
    if template and settings.whatsapp_language not in {str(code.value) for code in TemplateLanguage}:
        raise PermanentError(
            f"WHATSAPP_TEMPLATE_LANGUAGE is {settings.whatsapp_language}, which WhatsApp does not know. "
            "Use the code shown for your template, such as en or en_US."
        )
    try:
        with _http_client() as session:
            client = WhatsApp(
                phone_id=settings.whatsapp_phone_id, token=settings.whatsapp_token, session=session
            )
            if template:
                # Template values must be on one line.
                details = " | ".join(line.strip() for line in body.splitlines() if line.strip())
                sent = client.send_template(
                    to=number, name=template, language=TemplateLanguage(settings.whatsapp_language),
                    params=[BodyText.params(subject, details[:TEMPLATE_TEXT_LIMIT])],
                )
            else:
                sent = client.send_message(to=number, text=f"*{subject}*\n\n{body}")
    except WhatsAppError as error:
        text = f"WhatsApp refused the message ({error.code}): {error.details or error.message}"
        if hint := WHATSAPP_HINTS.get(error.code):
            text += f" {hint}"
        busy = isinstance(error, (ThrottlingError, ServiceUnavailable, UnknownError))
        if busy or error.is_transient or (error.status_code or 0) >= 500:
            raise ConnectionError(text) from error
        raise PermanentError(text) from error
    how = f"template {template}" if template else (
        "plain text, which only arrives within 24 hours of this phone's last message to you")
    return f"Accepted by WhatsApp as {how} ({sent.id})"


class NotificationService:
    def __init__(self, db: DatabaseManager, settings: AlertSettings | None = None) -> None:
        self.db = db
        self.settings = settings or AlertSettings.load()

    def notify(self, event_key: str, subject: str, body: str) -> list[dict]:
        """Sends one alert on every channel that is on. A failure is logged, never raised."""
        email = self.settings.email_to or ("(no email recipient set)",)
        targets = [("email", r) for r in email]
        if self.settings.whatsapp_on:
            phones = self.settings.whatsapp_to or ("(no WhatsApp recipient set)",)
            targets += [("whatsapp", r) for r in phones]
        results = []
        for channel, recipient in targets:
            if self.db.was_notified(event_key, channel, recipient):
                continue
            status, detail = self._deliver(channel, recipient, subject, body)
            self.db.add_notification(
                event_key, channel, recipient, subject, body, status, detail
            )
            results.append({"channel": channel, "recipient": recipient,
                            "status": status, "detail": detail})
        return results

    def email_person(self, event_key: str, address: str, subject: str, body: str) -> dict:
        """Sends one email to one person, outside the alert recipients."""
        status, detail = self._deliver("email", address, subject, body)
        self.db.add_notification(event_key, "email", address, subject, body, status, detail)
        return {"status": status, "detail": detail}

    def _deliver(self, channel: str, recipient: str, subject: str, body: str) -> tuple[str, str]:
        settings = self.settings
        if settings.mode != "live":
            return "test", "Test mode: nothing was sent"
        missing = settings.email_missing if channel == "email" else settings.whatsapp_missing
        if missing:
            return "skipped", f"Not set in .env: {', '.join(missing)}"
        hour_ago = (datetime.now() - timedelta(hours=1)).strftime(TIMESTAMP_FORMAT)
        if self.db.count_sent_since(hour_ago) >= settings.max_per_hour:
            return "skipped", f"Hourly limit of {settings.max_per_hour} messages reached"

        error = ""
        for attempt in range(ATTEMPTS):
            try:
                if channel == "email":
                    return "sent", send_email(settings, recipient, subject, body)
                return "sent", send_whatsapp(settings, recipient, subject, body)
            except PermanentError as problem:
                return "failed", str(problem)
            except httpx.ReadTimeout:
                # WhatsApp may have taken the message, so a retry could send it twice.
                return "failed", "WhatsApp did not answer in time. The message may still arrive."
            except Exception as problem:  # network trouble: wait and try again
                error = f"{type(problem).__name__}: {problem}"
                if attempt < ATTEMPTS - 1:
                    time.sleep(2**attempt)
        return "failed", f"{error} (tried {ATTEMPTS} times)"
