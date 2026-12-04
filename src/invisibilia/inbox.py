"""Reading broker replies from the user's mailbox (IMAP).

The mailbox is opened read-only and messages are fetched with PEEK, so nothing
is marked as read, moved or deleted. Only headers are downloaded at first; the
full message is fetched only when it looks like a reply to one of our requests.
Mail that does not match a request is never stored.
"""

from __future__ import annotations

import email
import email.policy
import imaplib
import re
import ssl
from datetime import datetime, timedelta
from email.utils import parseaddr
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .composer import REF_PATTERN
from .engine import PUBLIC_MAIL_DOMAINS, _same_org, _sender_domain, ingest_email
from .models import MailboxCursor, Message, RemovalRequest, RequestStatus

MAX_MESSAGE_BYTES = 3_000_000
_HEADER_FIELDS = "FROM SUBJECT MESSAGE-ID IN-REPLY-TO REFERENCES CONTENT-TYPE"
_REF_RE = re.compile(REF_PATTERN)
_BOUNCE_RE = re.compile(
    r"mailer-daemon|postmaster|undeliver|delivery status|returned to sender", re.I
)


class InboxError(Exception):
    pass


def _connect(mail: dict[str, Any]) -> imaplib.IMAP4:
    host, port = mail["imap_host"], int(mail.get("imap_port") or 993)
    try:
        if mail.get("imap_security", "ssl") == "none":
            conn: imaplib.IMAP4 = imaplib.IMAP4(host, port, timeout=30)
        else:
            conn = imaplib.IMAP4_SSL(
                host, port, ssl_context=ssl.create_default_context(), timeout=30
            )
        conn.login(mail["imap_username"], mail.get("imap_password", ""))
    except imaplib.IMAP4.error as exc:
        raise InboxError(f"The mail server rejected the inbox login: {exc}") from exc
    except OSError as exc:
        raise InboxError(f"Could not reach the inbox server: {exc}") from exc
    return conn


def check(mail: dict[str, Any]) -> int:
    """Log in and open the folder. Returns the number of messages in it."""
    conn = _connect(mail)
    try:
        typ, data = conn.select(_quote(mail.get("imap_folder") or "INBOX"), readonly=True)
        if typ != "OK":
            raise InboxError(f"Could not open folder: {_text(data)}")
        return int(data[0] or 0)
    except imaplib.IMAP4.error as exc:
        raise InboxError(str(exc)) from exc
    finally:
        _close(conn)


def _quote(folder: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_.\-/]+", folder):
        return folder
    return '"' + folder.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _text(data: Any) -> str:
    try:
        return b" ".join(d for d in data if isinstance(d, bytes)).decode(errors="replace")
    except TypeError:
        return str(data)


def _close(conn: imaplib.IMAP4) -> None:
    try:
        conn.logout()
    except (imaplib.IMAP4.error, OSError):
        pass


def _candidate(headers: bytes, our_ids: set[str], domains: set[str]) -> bool:
    msg = email.message_from_bytes(headers, policy=email.policy.default)
    subject = str(msg.get("Subject", ""))
    sender_full = str(msg.get("From", ""))
    thread = re.findall(r"<[^<>\s]+>", f"{msg.get('In-Reply-To', '')} {msg.get('References', '')}")
    if any(t in our_ids for t in thread) or _REF_RE.search(subject):
        return True
    if _BOUNCE_RE.search(sender_full) or _BOUNCE_RE.search(subject):
        return True
    if "multipart/report" in str(msg.get("Content-Type", "")).lower():
        return True
    domain = _sender_domain(parseaddr(sender_full)[1].lower())
    return domain not in PUBLIC_MAIL_DOMAINS and any(_same_org(domain, d) for d in domains)


def poll_inbox(session: Session, mail: dict[str, Any], now: datetime) -> int:
    """Fetch new replies. Returns how many were matched to a request and stored."""
    earliest = session.scalar(
        select(func.min(RemovalRequest.sent_at)).where(
            RemovalRequest.sent_at.is_not(None), RemovalRequest.status != RequestStatus.CANCELLED
        )
    )
    if earliest is None:
        return 0
    our_ids = set(
        session.scalars(
            select(Message.message_id).where(Message.direction == "out", Message.message_id != "")
        )
    )
    domains = {
        _sender_domain(r)
        for r in session.scalars(
            select(RemovalRequest.recipient).where(RemovalRequest.sent_at.is_not(None)).distinct()
        )
    } - {""}

    folder = mail.get("imap_folder") or "INBOX"
    conn = _connect(mail)
    stored = 0
    try:
        typ, data = conn.select(_quote(folder), readonly=True)
        if typ != "OK":
            raise InboxError(f"Could not open folder {folder!r}: {_text(data)}")
        validity_data = conn.response("UIDVALIDITY")[1]
        uidvalidity = int(validity_data[0]) if validity_data and validity_data[0] else 0

        cursor = session.get(MailboxCursor, folder)
        if cursor is None:
            cursor = MailboxCursor(folder=folder, uidvalidity=uidvalidity, last_uid=0)
            session.add(cursor)
        if cursor.uidvalidity != uidvalidity:
            cursor.uidvalidity, cursor.last_uid = uidvalidity, 0

        if cursor.last_uid:
            typ, data = conn.uid("SEARCH", None, f"UID {cursor.last_uid + 1}:*")
        else:
            since = (earliest - timedelta(days=1)).strftime("%d-%b-%Y")
            typ, data = conn.uid("SEARCH", None, "SINCE", since)
        if typ != "OK":
            raise InboxError(f"Inbox search failed: {_text(data)}")
        uids = sorted(int(u) for u in (data[0] or b"").split() if int(u) > cursor.last_uid)

        for start in range(0, len(uids), 50):
            chunk = uids[start : start + 50]
            typ, data = conn.uid(
                "FETCH",
                ",".join(map(str, chunk)),
                f"(RFC822.SIZE BODY.PEEK[HEADER.FIELDS ({_HEADER_FIELDS})])",
            )
            if typ != "OK":
                raise InboxError(f"Could not read message headers: {_text(data)}")
            for item in data:
                if not isinstance(item, tuple):
                    continue
                meta = item[0].decode(errors="replace")
                uid_match = re.search(r"UID (\d+)", meta)
                size_match = re.search(r"RFC822\.SIZE (\d+)", meta)
                if not uid_match:
                    continue
                if size_match and int(size_match.group(1)) > MAX_MESSAGE_BYTES:
                    continue
                if not _candidate(item[1], our_ids, domains):
                    continue
                typ, full = conn.uid("FETCH", uid_match.group(1), "(BODY.PEEK[])")
                if typ != "OK" or not full or not isinstance(full[0], tuple):
                    continue
                if ingest_email(session, full[0][1], now) is not None:
                    stored += 1
            cursor.last_uid = max(cursor.last_uid, chunk[-1])
            session.commit()  # release the database between network round-trips
    except imaplib.IMAP4.error as exc:
        raise InboxError(f"Inbox error: {exc}") from exc
    except OSError as exc:
        raise InboxError(f"Lost connection to the inbox server: {exc}") from exc
    finally:
        _close(conn)
    return stored
