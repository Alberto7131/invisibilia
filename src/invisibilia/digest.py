from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import settings
from .engine import (
    STALE_CLAIM,
    last_send,
    note_transport_failure,
    sends_in_last_day,
)
from .mailer import (
    RecipientRejected,
    SmtpTransport,
    Transport,
    TransportError,
    build_email,
    new_message_id,
)
from .models import Event, Message, MessageState, Profile, RemovalRequest, RequestStatus

S = RequestStatus

PERIODS = {"daily": timedelta(days=1), "weekly": timedelta(days=7)}
SLACK = timedelta(hours=1)
REPEAT_UNCHANGED_AFTER = timedelta(days=7)
MAX_LISTED = 50
FRESH_EVENTS = (
    "created",
    "follow_up_drafted",
    "reply",
    "bounced",
    "overdue",
    "send_failed",
)
REMINDER_DRAFT = "Reminder awaiting your approval"
REPLY_TO_CHECK = "Reply needs checking"


def draft_request_ids(session: Session) -> set[int]:
    return set(
        session.scalars(
            select(Message.request_id).where(
                Message.direction == "out", Message.state == MessageState.DRAFT
            )
        )
    )


def reason(request: RemovalRequest, drafts: set[int]) -> str:
    if request.status in S.NEEDS_USER or request.status == S.DRAFT:
        return S.LABELS[request.status]
    if request.id in drafts:
        return REMINDER_DRAFT
    return REPLY_TO_CHECK


def needing_attention(session: Session, drafts: set[int]) -> list[RemovalRequest]:
    return list(
        session.scalars(
            select(RemovalRequest)
            .join(Profile)
            .where(
                RemovalRequest.status != S.CANCELLED,
                Profile.archived.is_(False),
                or_(
                    RemovalRequest.status.in_(S.NEEDS_USER),
                    RemovalRequest.needs_review.is_(True),
                    RemovalRequest.id.in_(drafts),
                ),
            )
            .order_by(RemovalRequest.id)
        )
    )


def latest_event_id(session: Session) -> int:
    return session.scalar(select(func.max(Event.id))) or 0


def fresh_ids(
    session: Session, requests: list[RemovalRequest], seen_event_id: int | None
) -> set[int]:
    ids = {request.id for request in requests}
    if seen_event_id is None:
        return ids
    found = session.scalars(
        select(Event.request_id).where(
            Event.request_id.in_(ids), Event.id > seen_event_id, Event.type.in_(FRESH_EVENTS)
        )
    )
    return set(found)


def compose(
    requests: list[RemovalRequest],
    drafts: set[int],
    fresh: set[int],
    first: bool,
    dashboard_url: str,
) -> tuple[str, str]:
    total = len(requests)
    subject = f"Invisibilia: {total} request{'s need' if total != 1 else ' needs'} you"
    ordered = sorted(
        requests, key=lambda r: (r.id not in fresh, r.broker.display_name.lower(), r.id)
    )
    lines = [f"{total} removal request{'s need' if total != 1 else ' needs'} your attention."]
    profiles = {request.profile_id for request in requests}
    if len(profiles) > 1:
        lines.append(f"They belong to {len(profiles)} profiles.")
    lines.append("")
    for label, count in sorted(Counter(reason(r, drafts) for r in requests).items()):
        lines.append(f"{label}: {count}")
    sections = (
        [("Needing attention", ordered)]
        if first or not fresh
        else [
            ("New since the last digest", [r for r in ordered if r.id in fresh]),
            ("Still open", [r for r in ordered if r.id not in fresh]),
        ]
    )
    listed = 0
    for heading, items in sections:
        if not items or listed >= MAX_LISTED:
            continue
        lines += ["", f"{heading}:"]
        for request in items[: MAX_LISTED - listed]:
            lines.append(f"- {request.broker.display_name}: {reason(request, drafts)}")
            listed += 1
    if total > listed:
        lines.append(f"- and {total - listed} more")
    lines.append("")
    if dashboard_url:
        lines.append(f"Open Invisibilia: {dashboard_url}")
    else:
        lines.append("Open Invisibilia on the machine it runs on to deal with them.")
    lines += [
        "",
        "You get this email because the digest is turned on in Settings, under Sending rules.",
    ]
    return subject, "\n".join(lines) + "\n"


def stamp(value: Any) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def send_digest(session: Session, now: datetime, transport: Transport | None = None) -> int:
    policy = settings.get(session, "policy")
    period = PERIODS.get(policy.get("digest", "off"))
    if period is None:
        return 0
    mail = settings.get(session, "mail")
    runtime = settings.get(session, "runtime")
    if not settings.smtp_ready(mail):
        return 0

    claimed_at = stamp(runtime.get("digest_claimed_at"))
    if claimed_at is not None:
        if now - claimed_at < STALE_CLAIM:
            return 0
        settings.update(
            session,
            "runtime",
            digest_sent_at=claimed_at.isoformat(),
            digest_seen_event_id=runtime.get("digest_claimed_event_id", 0),
            digest_claimed_at="",
        )
        session.commit()
        return 0

    sent_at = stamp(runtime.get("digest_sent_at"))
    if sent_at is not None and now - sent_at < period - SLACK:
        return 0
    refused_at = stamp(runtime.get("digest_refused_at"))
    if refused_at is not None and now - refused_at < period - SLACK:
        return 0
    drafts = draft_request_ids(session)
    requests = needing_attention(session, drafts)
    if not requests:
        return 0
    seen = runtime.get("digest_seen_event_id") if sent_at is not None else None
    fresh = fresh_ids(session, requests, None if seen is None else int(seen))
    repeat_due = sent_at is None or now - sent_at >= REPEAT_UNCHANGED_AFTER - SLACK
    if not fresh and not repeat_due:
        return 0

    backoff = stamp(runtime.get("mail_backoff_until"))
    if backoff is not None and backoff > now:
        return 0
    if sends_in_last_day(session, runtime, now) >= int(policy["daily_limit"]):
        return 0
    interval = int(policy["min_interval_seconds"])
    previous = last_send(session, runtime)
    if previous and interval > 0 and (now - previous).total_seconds() < interval:
        return 0

    watermark = latest_event_id(session)
    subject, body = compose(
        requests, drafts, fresh, sent_at is None, str(policy.get("dashboard_url", ""))
    )
    outgoing = build_email(
        mail=mail,
        to_addr=mail["from_email"],
        subject=subject,
        body=body,
        message_id=new_message_id(mail["from_email"]),
    )
    outgoing["Auto-Submitted"] = "auto-generated"

    settings.update(
        session,
        "runtime",
        digest_claimed_at=now.isoformat(),
        digest_claimed_event_id=watermark,
    )
    session.commit()
    try:
        (transport or SmtpTransport(mail)).send(outgoing)
    except RecipientRejected as exc:
        settings.update(
            session,
            "runtime",
            digest_claimed_at="",
            digest_refused_at=now.isoformat(),
            digest_error=str(exc),
        )
        session.commit()
        return 0
    except TransportError as exc:
        settings.update(session, "runtime", digest_claimed_at="")
        note_transport_failure(session, settings.get(session, "runtime"), exc, now)
        session.commit()
        return 0
    settings.update(
        session,
        "runtime",
        digest_sent_at=now.isoformat(),
        digest_seen_event_id=watermark,
        digest_claimed_at="",
        digest_refused_at="",
        digest_error="",
        mail_error="",
        mail_failures=0,
        mail_backoff_until="",
    )
    session.commit()
    return 1
