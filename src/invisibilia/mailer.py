"""Sending email through the user's own mailbox (SMTP)."""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from typing import Any, Protocol


class TransportError(Exception):
    """The mail server could not be used at all (connection, login). Stop and retry later."""


class RecipientRejected(Exception):
    """The server refused this particular recipient. Retrying will not help."""


class Transport(Protocol):
    def send(self, email: EmailMessage) -> None: ...


class SmtpTransport:
    def __init__(self, mail: dict[str, Any], timeout: int = 30):
        self.mail = mail
        self.timeout = timeout

    def _connect(self) -> smtplib.SMTP:
        host, port = self.mail["smtp_host"], int(self.mail.get("smtp_port") or 587)
        security = self.mail.get("smtp_security", "starttls")
        context = ssl.create_default_context()
        try:
            if security == "ssl":
                server: smtplib.SMTP = smtplib.SMTP_SSL(
                    host, port, timeout=self.timeout, context=context
                )
            else:
                server = smtplib.SMTP(host, port, timeout=self.timeout)
                if security == "starttls":
                    server.starttls(context=context)
            if self.mail.get("smtp_username"):
                server.login(self.mail["smtp_username"], self.mail.get("smtp_password", ""))
        except (smtplib.SMTPException, OSError) as exc:
            raise TransportError(_describe(exc)) from exc
        return server

    def send(self, email: EmailMessage) -> None:
        server = self._connect()
        try:
            server.send_message(email)
        except smtplib.SMTPRecipientsRefused as exc:
            raise RecipientRejected(_describe(exc)) from exc
        except smtplib.SMTPResponseException as exc:
            if 500 <= exc.smtp_code < 600 and exc.smtp_code not in (530, 535):
                raise RecipientRejected(_describe(exc)) from exc
            raise TransportError(_describe(exc)) from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise TransportError(_describe(exc)) from exc
        finally:
            try:
                server.quit()
            except (smtplib.SMTPException, OSError):
                pass

    def check(self) -> None:
        """Connect and log in without sending anything."""
        server = self._connect()
        try:
            server.noop()
        finally:
            try:
                server.quit()
            except (smtplib.SMTPException, OSError):
                pass


def _describe(exc: BaseException) -> str:
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return (
            "The mail server rejected the username or password. Many providers need an "
            "app password rather than your normal one."
        )
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        details = "; ".join(
            f"{addr}: {code} {msg.decode(errors='replace') if isinstance(msg, bytes) else msg}"
            for addr, (code, msg) in exc.recipients.items()
        )
        return f"Recipient refused ({details})"
    if isinstance(exc, smtplib.SMTPResponseException):
        msg = exc.smtp_error
        text = msg.decode(errors="replace") if isinstance(msg, bytes) else str(msg)
        return f"Mail server said: {exc.smtp_code} {text}"
    return f"{type(exc).__name__}: {exc}"


def new_message_id(from_email: str) -> str:
    domain = from_email.rsplit("@", 1)[-1] if "@" in from_email else "invisibilia.invalid"
    return make_msgid(domain=domain)


def build_email(
    *,
    mail: dict[str, Any],
    to_addr: str,
    subject: str,
    body: str,
    message_id: str,
    in_reply_to: str = "",
) -> EmailMessage:
    email = EmailMessage()
    email["From"] = formataddr((mail.get("from_name", ""), mail["from_email"]))
    email["To"] = to_addr
    email["Subject"] = subject
    email["Date"] = formatdate(localtime=False)
    email["Message-ID"] = message_id
    if in_reply_to:
        email["In-Reply-To"] = in_reply_to
        email["References"] = in_reply_to
    email.set_content(body)
    return email
