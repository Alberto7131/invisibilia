"""The removal engine: creating requests, sending them, reading replies, following up.

Everything here is driven by `tick()`, which is safe to call as often as you
like: each step looks at the database and does only what is due.
"""

from __future__ import annotations

import email
import email.policy
import html
import re
import threading
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import parseaddr, parsedate_to_datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import classifier, settings
from .composer import REF_PATTERN, compose_follow_up, compose_initial, new_ref
from .mailer import (
    RecipientRejected,
    SmtpTransport,
    Transport,
    TransportError,
    build_email,
    new_message_id,
)
from .models import (
    Broker,
    Event,
    Message,
    MessageState,
    Profile,
    RemovalRequest,
    RequestStatus,
    utcnow,
)
from .regulations import regulation_by_id, regulation_for

S = RequestStatus

# Replies from these domains say nothing about which broker is writing.
PUBLIC_MAIL_DOMAINS = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "msn.com",
    "yahoo.com", "ymail.com", "icloud.com", "me.com", "mac.com", "aol.com", "proton.me",
    "protonmail.com", "gmx.com", "gmx.de", "gmx.net", "web.de", "mail.com", "zoho.com",
    "yandex.com", "fastmail.com", "hey.com",
}  # fmt: skip

MAX_BODY_CHARS = 20_000
MAX_SEND_ATTEMPTS = 5
STALE_CLAIM = timedelta(minutes=15)
_tick_lock = threading.Lock()
_REF_RE = re.compile(REF_PATTERN)


def log(request: RemovalRequest, type_: str, detail: str = "", now: datetime | None = None) -> None:
    now = now or utcnow()
    request.events.append(Event(type=type_, detail=detail, at=now))
    request.last_activity_at = now


# -- planning ----------------------------------------------------------------


def latest_requests(session: Session, profile_id: int) -> dict[int, RemovalRequest]:
    """The most recent request per broker for a profile."""
    latest: dict[int, RemovalRequest] = {}
    rows = session.scalars(
        select(RemovalRequest)
        .where(RemovalRequest.profile_id == profile_id)
        .order_by(RemovalRequest.cycle)
    )
    for request in rows:
        latest[request.broker_id] = request
    return latest


def eligible_brokers(session: Session, profile: Profile) -> list[Broker]:
    """Brokers we could contact now: enabled, reachable, and without a live request."""
    latest = latest_requests(session, profile.id)
    brokers = session.scalars(select(Broker).where(Broker.enabled).order_by(Broker.name)).all()
    return [
        broker
        for broker in brokers
        if broker.contact_email
        and (
            broker.id not in latest
            or latest[broker.id].status in (S.CANCELLED, S.REJECTED, S.OVERDUE)
        )
    ]


def create_request(
    session: Session, profile: Profile, broker: Broker, now: datetime, cycle: int = 1
) -> RemovalRequest:
    policy = settings.get(session, "policy")
    data = profile.data
    reg = regulation_for(data.get("country"), data.get("region"))
    ref = new_ref()
    subject, body = compose_initial(profile, broker, reg, ref)
    auto = policy["approval"] == "auto"
    request = RemovalRequest(
        profile=profile,
        broker=broker,
        cycle=cycle,
        ref=ref,
        regulation=reg.id,
        status=S.QUEUED if auto else S.DRAFT,
        recipient=broker.contact_email,
        created_at=now,
        last_activity_at=now,
    )
    request.messages.append(
        Message(
            direction="out",
            kind="initial",
            state=MessageState.QUEUED if auto else MessageState.DRAFT,
            subject=subject,
            body=body,
            to_addr=broker.contact_email,
            created_at=now,
        )
    )
    session.add(request)
    log(request, "created", f"Request drafted under {reg.short}.", now)
    if cycle > 1:
        log(request, "recurring", f"Repeat request, round {cycle}.", now)
    return request


def start_campaign(
    session: Session, profile: Profile, broker_ids: list[int], now: datetime | None = None
) -> int:
    """Create requests for the chosen brokers. Returns how many were created."""
    now = now or utcnow()
    latest = latest_requests(session, profile.id)
    wanted = set(broker_ids)
    created = 0
    for broker in eligible_brokers(session, profile):
        if broker.id not in wanted:
            continue
        previous = latest.get(broker.id)
        create_request(session, profile, broker, now, cycle=(previous.cycle + 1) if previous else 1)
        created += 1
    session.flush()
    return created


def refresh_drafts(session: Session, profile: Profile) -> int:
    """Re-write unsent first letters after the profile changed."""
    count = 0
    for request in profile.requests:
        if request.status not in (S.DRAFT, S.QUEUED):
            continue
        reg = regulation_for(profile.data.get("country"), profile.data.get("region"))
        request.regulation = reg.id
        for message in request.messages:
            if message.kind == "initial" and message.state in (
                MessageState.DRAFT,
                MessageState.QUEUED,
            ):
                message.subject, message.body = compose_initial(
                    profile, request.broker, reg, request.ref
                )
                count += 1
    return count


# -- approval ----------------------------------------------------------------


def approve_messages(session: Session, message_ids: list[int], now: datetime | None = None) -> int:
    now = now or utcnow()
    count = 0
    for message in session.scalars(select(Message).where(Message.id.in_(message_ids))):
        if message.state != MessageState.DRAFT:
            continue
        message.state = MessageState.QUEUED
        request = message.request
        if message.kind == "initial" and request.status == S.DRAFT:
            request.status = S.QUEUED
        log(request, "approved", "You approved this email for sending.", now)
        count += 1
    return count


def discard_message(session: Session, message: Message, now: datetime | None = None) -> None:
    """Throw away an unsent email."""
    now = now or utcnow()
    if message.state not in (MessageState.DRAFT, MessageState.QUEUED, MessageState.FAILED):
        return
    request = message.request
    if message.kind == "initial":
        request.status = S.CANCELLED
        log(request, "cancelled", "Request cancelled before sending.", now)
    else:
        grace = settings.get(session, "policy")["follow_up_grace_days"]
        request.due_at = now + timedelta(days=grace)
        log(request, "discarded", "Reminder discarded; will check again later.", now)
    request.messages.remove(message)


# -- sending -----------------------------------------------------------------


def record_sent(
    session: Session, message: Message, now: datetime, how: str = "Sent from your mailbox."
) -> None:
    request = message.request
    policy = settings.get(session, "policy")
    message.state = MessageState.SENT
    message.sent_at = now
    message.error = ""
    if message.kind == "initial":
        reg = regulation_by_id(request.regulation)
        request.status = S.SENT
        request.sent_at = now
        request.due_at = now + timedelta(days=reg.deadline_days)
        log(request, "sent", f"{how} Reply due by {request.due_at:%d %b %Y}.", now)
    else:
        request.follow_ups += 1
        request.due_at = now + timedelta(days=policy["follow_up_grace_days"])
        if request.status in (S.OVERDUE, S.BOUNCED):
            request.status = S.SENT
        log(request, "follow_up_sent", f"Reminder {request.follow_ups} sent.", now)


def _backoff_active(runtime: dict[str, Any], now: datetime) -> bool:
    until = runtime.get("mail_backoff_until")
    return bool(until) and datetime.fromisoformat(until) > now


def recent_digest(runtime: dict[str, Any], now: datetime) -> datetime | None:
    stamp = runtime.get("digest_sent_at")
    if not stamp:
        return None
    sent_at = datetime.fromisoformat(stamp)
    return sent_at if sent_at > now - timedelta(hours=24) else None


def sends_in_last_day(session: Session, runtime: dict[str, Any], now: datetime) -> int:
    day_ago = now - timedelta(hours=24)
    messages = session.scalar(
        select(func.count(Message.id)).where(
            Message.direction == "out",
            Message.state == MessageState.SENT,
            Message.sent_at > day_ago,
        )
    )
    return messages + (1 if recent_digest(runtime, now) else 0)


def last_send(session: Session, runtime: dict[str, Any]) -> datetime | None:
    last_message = session.scalar(
        select(func.max(Message.sent_at)).where(
            Message.direction == "out", Message.state == MessageState.SENT
        )
    )
    stamp = runtime.get("digest_sent_at")
    candidates = [t for t in (last_message, datetime.fromisoformat(stamp) if stamp else None) if t]
    return max(candidates) if candidates else None


def note_transport_failure(
    session: Session, runtime: dict[str, Any], exc: Exception, now: datetime
) -> None:
    failures = int(runtime.get("mail_failures", 0)) + 1
    wait = (5, 15, 60)[min(failures, 3) - 1]
    settings.update(
        session,
        "runtime",
        mail_error=str(exc),
        mail_failures=failures,
        mail_backoff_until=(now + timedelta(minutes=wait)).isoformat(),
    )


def send_due(
    session: Session, now: datetime | None = None, transport: Transport | None = None
) -> int:
    """Send approved emails, respecting the daily limit and the gap between sends."""
    now = now or utcnow()
    mail = settings.get(session, "mail")
    policy = settings.get(session, "policy")
    runtime = settings.get(session, "runtime")
    if transport is None:
        if not settings.smtp_ready(mail) or _backoff_active(runtime, now):
            return 0
        transport = SmtpTransport(mail)

    # A sender that died mid-send leaves its email claimed; put those back in the queue.
    session.execute(
        update(Message)
        .where(Message.state == MessageState.SENDING, Message.claimed_at < now - STALE_CLAIM)
        .values(state=MessageState.QUEUED)
    )

    sent_today = sends_in_last_day(session, runtime, now)
    last_sent = last_send(session, runtime)
    interval = int(policy["min_interval_seconds"])
    per_tick = 1 if interval > 0 else 20
    sent = 0
    while sent < per_tick and sent_today + sent < int(policy["daily_limit"]):
        if last_sent and interval > 0 and (now - last_sent).total_seconds() < interval:
            break
        message = session.scalars(
            select(Message)
            .join(RemovalRequest)
            .join(Profile)
            .where(
                Message.direction == "out",
                Message.state == MessageState.QUEUED,
                RemovalRequest.status != S.CANCELLED,
                Profile.archived.is_(False),
            )
            .order_by(Message.id)
            .limit(1)
        ).first()
        if message is None:
            break
        # Claim it atomically, so two senders (scheduler, "Check now", cron) never both send it.
        claimed = session.execute(
            update(Message)
            .where(Message.id == message.id, Message.state == MessageState.QUEUED)
            .values(
                state=MessageState.SENDING,
                claimed_at=now,
                attempts=Message.attempts + 1,
                from_addr=mail.get("from_email", ""),
                message_id=message.message_id or new_message_id(mail.get("from_email", "")),
            )
        ).rowcount
        session.commit()  # never hold the database lock while talking to the mail server
        if not claimed:
            continue
        session.refresh(message)
        request = message.request
        outgoing = build_email(
            mail=mail,
            to_addr=message.to_addr,
            subject=message.subject,
            body=message.body,
            message_id=message.message_id,
            in_reply_to=message.in_reply_to,
        )
        try:
            transport.send(outgoing)
        except RecipientRejected as exc:
            message.state = MessageState.FAILED
            message.error = str(exc)
            request.status = S.BOUNCED
            log(request, "bounced", f"The mail server refused the address: {exc}", now)
            session.commit()
            continue
        except TransportError as exc:
            message.error = str(exc)
            message.state = MessageState.QUEUED
            if message.attempts >= MAX_SEND_ATTEMPTS:
                message.state = MessageState.FAILED
                request.needs_review = True
                log(
                    request, "send_failed", f"Gave up after {message.attempts} attempts: {exc}", now
                )
            note_transport_failure(session, runtime, exc, now)
            session.commit()
            break
        record_sent(session, message, now)
        session.commit()
        last_sent = now
        sent += 1
        if runtime.get("mail_error"):
            runtime = settings.update(
                session, "runtime", mail_error="", mail_failures=0, mail_backoff_until=""
            )
    session.flush()
    return sent


# -- follow-ups and repeats --------------------------------------------------


def _has_pending_outgoing(request: RemovalRequest) -> bool:
    return any(
        m.direction == "out" and m.state in (MessageState.DRAFT, MessageState.QUEUED)
        for m in request.messages
    )


def schedule_follow_ups(session: Session, now: datetime | None = None) -> int:
    """Write reminders for requests whose deadline has passed without an answer."""
    now = now or utcnow()
    policy = settings.get(session, "policy")
    auto = policy["approval"] == "auto"
    created = 0
    overdue = session.scalars(
        select(RemovalRequest)
        .join(Profile)
        .where(
            RemovalRequest.status.in_(S.WAITING),
            RemovalRequest.due_at <= now,
            Profile.archived.is_(False),
        )
    ).all()
    for request in overdue:
        if _has_pending_outgoing(request):
            continue
        if request.follow_ups >= int(policy["max_follow_ups"]):
            request.status = S.OVERDUE
            log(
                request,
                "overdue",
                "No answer after the deadline and all reminders. You can escalate to the regulator.",
                now,
            )
            continue
        number = request.follow_ups + 1
        subject, body = compose_follow_up(
            request, number=number, grace_days=int(policy["follow_up_grace_days"]), now=now
        )
        first = next((m for m in request.messages if m.kind == "initial"), None)
        request.messages.append(
            Message(
                direction="out",
                kind="follow_up",
                state=MessageState.QUEUED if auto else MessageState.DRAFT,
                subject=subject,
                body=body,
                to_addr=request.recipient,
                in_reply_to=first.message_id if first else "",
                created_at=now,
            )
        )
        log(request, "follow_up_drafted", f"Deadline passed; reminder {number} written.", now)
        created += 1
    session.flush()
    return created


def schedule_recurrence(session: Session, now: datetime | None = None) -> int:
    """Brokers re-acquire data. Ask again once a resolved request is old enough."""
    now = now or utcnow()
    policy = settings.get(session, "policy")
    if not policy["recurrence_enabled"]:
        return 0
    cutoff = now - timedelta(days=int(policy["recurrence_days"]))
    created = 0
    for profile in session.scalars(select(Profile).where(Profile.archived.is_(False))):
        for request in latest_requests(session, profile.id).values():
            broker = request.broker
            if (
                request.status in S.RESOLVED
                and request.completed_at is not None
                and request.completed_at <= cutoff
                and broker.enabled
                and broker.contact_email
            ):
                create_request(session, profile, broker, now, cycle=request.cycle + 1)
                created += 1
    session.flush()
    return created


# -- incoming mail -----------------------------------------------------------


def _html_to_text(markup: str) -> str:
    markup = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", markup)
    markup = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", markup)
    text = html.unescape(re.sub(r"<[^>]+>", " ", markup))
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def _texts(msg: EmailMessage) -> tuple[str, str]:
    """Return (readable body, everything searchable) for an email."""
    body = ""
    try:
        part = msg.get_body(preferencelist=("plain", "html"))
        if part is not None:
            content = part.get_content()
            body = _html_to_text(content) if part.get_content_type() == "text/html" else content
    except (LookupError, ValueError, AttributeError):
        body = ""
    haystack = [body]
    for part in msg.walk():
        ctype = part.get_content_type()
        try:
            if ctype in ("message/rfc822", "text/rfc822-headers", "message/delivery-status"):
                haystack.append(part.as_string())
            elif ctype.startswith("text/") and not part.is_multipart():
                haystack.append(str(part.get_content()))
        except (LookupError, ValueError, AttributeError):
            continue
    if not body.strip():
        body = "\n".join(h for h in haystack if h).strip()
    return body.strip(), "\n".join(haystack)


def _sender_domain(address: str) -> str:
    return address.rsplit("@", 1)[-1].lower() if "@" in address else ""


def _same_org(a: str, b: str) -> bool:
    return bool(a and b) and (a == b or a.endswith("." + b) or b.endswith("." + a))


def match_request(
    session: Session, *, thread_ids: list[str], text: str, sender: str
) -> tuple[RemovalRequest | None, bool]:
    """Find which request an incoming email belongs to. Returns (request, was_ambiguous)."""
    if thread_ids:
        hit = session.scalars(
            select(Message).where(Message.direction == "out", Message.message_id.in_(thread_ids))
        ).first()
        if hit:
            return hit.request, False
    for ref in dict.fromkeys(_REF_RE.findall(text)):
        request = session.scalars(select(RemovalRequest).where(RemovalRequest.ref == ref)).first()
        if request:
            return request, False
    domain = _sender_domain(sender)
    if domain and domain not in PUBLIC_MAIL_DOMAINS:
        candidates = [
            r
            for r in session.scalars(
                select(RemovalRequest)
                .where(RemovalRequest.sent_at.is_not(None), RemovalRequest.status != S.CANCELLED)
                .order_by(RemovalRequest.sent_at.desc())
            )
            if _same_org(domain, _sender_domain(r.recipient))
        ]
        if candidates:
            return candidates[0], len(candidates) > 1
    return None, False


def ingest_email(session: Session, raw: bytes, now: datetime | None = None) -> Message | None:
    """Store a broker's reply and update its request. Unrelated mail is ignored, not stored."""
    now = now or utcnow()
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    message_id = str(msg.get("Message-ID", "")).strip()
    if (
        message_id
        and session.scalars(
            select(Message.id).where(Message.direction == "in", Message.message_id == message_id)
        ).first()
    ):
        return None

    subject = str(msg.get("Subject", "")).strip()
    sender = parseaddr(str(msg.get("From", "")))[1].lower()
    in_reply_to = str(msg.get("In-Reply-To", "")).strip()
    thread_ids = re.findall(r"<[^<>\s]+>", f"{in_reply_to} {msg.get('References', '')}")
    body, haystack = _texts(msg)

    request, ambiguous = match_request(
        session, thread_ids=thread_ids, text=f"{subject}\n{haystack}", sender=sender
    )
    if request is None:
        return None

    auto = str(msg.get("Auto-Submitted", "no")).lower() not in ("", "no")
    is_report = msg.get_content_type() == "multipart/report"
    result = classifier.classify(
        subject, body, sender=str(msg.get("From", "")), auto_submitted=auto, is_report=is_report
    )
    try:
        received = parsedate_to_datetime(str(msg.get("Date"))).astimezone(UTC).replace(tzinfo=None)
    except (TypeError, ValueError):
        received = now
    stored = Message(
        direction="in",
        kind="reply",
        state=MessageState.RECEIVED,
        subject=subject[:500],
        body=body[:MAX_BODY_CHARS],
        from_addr=sender,
        to_addr="",
        message_id=message_id,
        in_reply_to=in_reply_to[:300],
        classification=result.label,
        confidence=result.confidence,
        created_at=now,
        sent_at=min(received, now),
    )
    request.messages.append(stored)
    apply_classification(request, result, now, ambiguous=ambiguous)
    session.flush()
    return stored


def apply_classification(
    request: RemovalRequest,
    result: classifier.Classification,
    now: datetime,
    *,
    ambiguous: bool = False,
) -> None:
    label = result.label
    described = classifier.LABELS[label]
    log(request, "reply", f"Reply received: {described.lower()}.", now)
    if request.status == S.CANCELLED:
        return
    if ambiguous or result.needs_review:
        request.needs_review = True

    resolved = request.status in S.RESOLVED
    if label == classifier.BOUNCE:
        if not resolved:
            request.status = S.BOUNCED
    elif label in (classifier.COMPLETED, classifier.NO_DATA):
        request.status = S.COMPLETED if label == classifier.COMPLETED else S.NO_DATA
        request.completed_at = request.completed_at if resolved else now
    elif label in (classifier.NEEDS_VERIFICATION, classifier.USE_WEB_FORM):
        if resolved:
            request.needs_review = True
        else:
            request.status = S.ACTION_REQUIRED
    elif label == classifier.REJECTED:
        if resolved:
            request.needs_review = True
        else:
            request.status = S.REJECTED
    elif label == classifier.ACKNOWLEDGED:
        if request.status == S.SENT:
            request.status = S.ACKNOWLEDGED
    # OTHER: leave the status alone; needs_review is already set.


# -- manual control ----------------------------------------------------------


def set_status(
    session: Session, request: RemovalRequest, status: str, now: datetime | None = None
) -> None:
    """The user overrides what we think happened."""
    now = now or utcnow()
    if status not in S.ALL:
        raise ValueError(f"Unknown status: {status}")
    request.status = status
    request.needs_review = False
    if status in S.RESOLVED:
        request.completed_at = request.completed_at or now
    else:
        request.completed_at = None
    if status in (S.CANCELLED, *S.RESOLVED):
        for message in list(request.messages):
            if message.direction == "out" and message.state in (
                MessageState.DRAFT,
                MessageState.QUEUED,
            ):
                request.messages.remove(message)
    log(request, "status_set", f"You marked this as: {S.LABELS[status].lower()}.", now)
    session.flush()


def mark_sent_manually(session: Session, message: Message, now: datetime | None = None) -> None:
    now = now or utcnow()
    if message.state in (MessageState.DRAFT, MessageState.QUEUED, MessageState.FAILED):
        record_sent(session, message, now, how="You sent this yourself.")


# -- the heartbeat -----------------------------------------------------------


def tick(
    session: Session,
    now: datetime | None = None,
    transport: Transport | None = None,
    poll: Any = None,
) -> dict[str, int]:
    """Do everything that is due. Safe to call at any time."""
    summary = {"received": 0, "follow_ups": 0, "recurring": 0, "sent": 0, "digest": 0}
    if not _tick_lock.acquire(blocking=False):
        return summary  # another tick is already running in this process
    try:
        return _tick(session, summary, now or utcnow(), transport, poll)
    finally:
        _tick_lock.release()


def _tick(
    session: Session, summary: dict[str, int], now: datetime, transport: Transport | None, poll: Any
) -> dict[str, int]:
    demo = settings.get(session, "demo")["enabled"]
    mail = settings.get(session, "mail")
    runtime = settings.get(session, "runtime")

    if not demo and (poll is not None or settings.imap_ready(mail)):
        last = runtime.get("last_inbox_check")
        if (
            poll is not None
            or not last
            or now - datetime.fromisoformat(last) >= timedelta(minutes=5)
        ):
            from . import inbox

            try:
                summary["received"] = (poll or inbox.poll_inbox)(session, mail, now)
                settings.update(
                    session, "runtime", inbox_error="", last_inbox_check=now.isoformat()
                )
            except inbox.InboxError as exc:
                settings.update(
                    session, "runtime", inbox_error=str(exc), last_inbox_check=now.isoformat()
                )

    summary["follow_ups"] = schedule_follow_ups(session, now)
    summary["recurring"] = schedule_recurrence(session, now)
    session.commit()
    if not demo:
        from . import digest

        summary["digest"] = digest.send_digest(session, now, transport)
        summary["sent"] = send_due(session, now, transport)
    settings.update(session, "runtime", last_tick=now.isoformat())
    session.commit()
    return summary
