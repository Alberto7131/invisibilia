"""Application settings, stored encrypted in the database."""

from __future__ import annotations

import copy
from typing import Any

from sqlalchemy.orm import Session

from .models import Setting

DEFAULTS: dict[str, dict[str, Any]] = {
    "mail": {
        "from_name": "",
        "from_email": "",
        "smtp_host": "",
        "smtp_port": 587,
        "smtp_security": "starttls",  # starttls | ssl | none
        "smtp_username": "",
        "smtp_password": "",
        "imap_enabled": False,
        "imap_host": "",
        "imap_port": 993,
        "imap_security": "ssl",  # ssl | none (plain, for a local test server only)
        "imap_username": "",
        "imap_password": "",
        "imap_folder": "INBOX",
    },
    "policy": {
        "approval": "review",  # review: you approve every email | auto: send without asking
        "daily_limit": 40,
        "min_interval_seconds": 60,
        "max_follow_ups": 2,
        "follow_up_grace_days": 14,
        "recurrence_enabled": True,
        "recurrence_days": 90,
        "digest": "off",
        "dashboard_url": "",
    },
    "auth": {"password_hash": ""},
    "runtime": {
        "last_tick": "",
        "mail_error": "",
        "inbox_error": "",
        "last_inbox_check": "",
        "digest_sent_at": "",
        "digest_claimed_at": "",
        "digest_refused_at": "",
        "digest_error": "",
    },
    "demo": {"enabled": False},
    "registry": {},
}


def get(session: Session, key: str) -> dict[str, Any]:
    merged = copy.deepcopy(DEFAULTS.get(key, {}))
    row = session.get(Setting, key)
    if row is not None and isinstance(row.value, dict):
        merged.update(row.value)
    return merged


def put(session: Session, key: str, value: dict[str, Any]) -> None:
    row = session.get(Setting, key)
    if row is None:
        session.add(Setting(key=key, value=value))
    else:
        row.value = value
    session.flush()


def update(session: Session, key: str, **changes: Any) -> dict[str, Any]:
    value = get(session, key)
    value.update(changes)
    put(session, key, value)
    return value


def smtp_ready(mail: dict[str, Any]) -> bool:
    return bool(mail.get("smtp_host") and mail.get("from_email"))


def imap_ready(mail: dict[str, Any]) -> bool:
    return bool(mail.get("imap_enabled") and mail.get("imap_host") and mail.get("imap_username"))
