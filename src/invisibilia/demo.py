"""A fictional data set for trying the app out. Nothing is ever sent in demo mode."""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from email.message import EmailMessage

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import engine, settings
from .models import Broker, Profile, RemovalRequest, utcnow

DEMO_PROFILE = {
    "full_name": "Alex Example",
    "other_names": ["Alexandra Example"],
    "emails": ["alex@example.org"],
    "phones": ["+1 555 0100"],
    "address": {
        "line1": "1 Sample Street",
        "line2": "",
        "city": "Sacramento",
        "region": "CA",
        "postal_code": "95814",
        "country": "US",
    },
    "previous_addresses": [],
    "date_of_birth": "",
    "country": "US",
    "region": "CA",
    "disclose": {"address": True, "other_names": True, "phones": False, "date_of_birth": False},
    "agent_name": "",
}

_REPLIES = {
    "completed": "Hello,\n\nWe have processed your request. Your personal information has been deleted from our systems and you have been opted out of any future sale.\n\nRegards,\nPrivacy Team",
    "no_data": "Hello,\n\nWe searched our records using the details you provided and could not find any information associated with you. No further action is needed.\n\nPrivacy Office",
    "acknowledged": "Thank you for contacting us. We have received your request and will respond within 45 days.\n\nThis is an automated message.",
    "needs_verification": "Hello,\n\nTo proceed, please verify your identity by replying with your current state of residence and confirming the email address associated with your records.\n\nPrivacy Operations",
    "use_web_form": "Hello,\n\nWe are unable to process requests by email. Please submit your request through our privacy portal so that we can verify it.\n\nThank you",
    "rejected": "Hello,\n\nWe are unable to process your request because we could not confirm that the law you cite applies to our business.\n\nLegal Department",
}


class _NullTransport:
    def send(self, email: EmailMessage) -> None:
        return None


def _reply(request: RemovalRequest, kind: str) -> bytes:
    msg = EmailMessage()
    first = request.messages[0]
    msg["From"] = request.recipient
    msg["To"] = "alex@example.org"
    msg["Subject"] = "Re: " + first.subject
    msg["Message-ID"] = f"<demo-{request.ref}-{kind}@demo.invalid>"
    msg["In-Reply-To"] = first.message_id
    msg.set_content(_REPLIES[kind])
    return msg.as_bytes()


def seed(session: Session, now: datetime | None = None, size: int = 120) -> Profile:
    """Create a fictional profile with a campaign already under way."""
    if session.scalar(select(func.count(Profile.id))):
        raise RuntimeError("Demo data can only be created in an empty instance.")
    now = now or utcnow()
    rng = random.Random(7)
    settings.update(session, "demo", enabled=True)
    settings.update(session, "mail", from_email="alex@example.org", from_name="Alex Example")
    settings.update(session, "policy", min_interval_seconds=0, daily_limit=10_000)

    profile = Profile(label="Alex (demo)", data=dict(DEMO_PROFILE), is_self=True)
    session.add(profile)
    session.flush()

    brokers = session.scalars(select(Broker).where(Broker.enabled).order_by(Broker.name)).all()
    chosen = rng.sample(brokers, min(size, len(brokers)))
    start = now - timedelta(days=62)
    engine.start_campaign(session, profile, [b.id for b in chosen], start)
    requests = sorted(profile.requests, key=lambda r: r.id)

    # The last few stay as drafts waiting for approval.
    to_send = requests[: int(len(requests) * 0.9)]
    engine.approve_messages(session, [r.messages[0].id for r in to_send], start)
    transport = _NullTransport()
    for index, request in enumerate(to_send):
        sent_at = start + timedelta(days=index // 30, minutes=index * 3)
        engine.send_due(session, sent_at, transport)
        roll = rng.random()
        delay = timedelta(days=rng.randint(1, 30), hours=rng.randint(0, 20))
        when = min(sent_at + delay, now - timedelta(hours=1))
        if roll < 0.46:
            engine.ingest_email(session, _reply(request, "completed"), when)
        elif roll < 0.60:
            engine.ingest_email(session, _reply(request, "no_data"), when)
        elif roll < 0.72:
            engine.ingest_email(session, _reply(request, "acknowledged"), when)
        elif roll < 0.78:
            engine.ingest_email(session, _reply(request, "needs_verification"), when)
        elif roll < 0.82:
            engine.ingest_email(session, _reply(request, "use_web_form"), when)
        elif roll < 0.84:
            engine.ingest_email(session, _reply(request, "rejected"), when)
        # the rest have not answered yet
    engine.schedule_follow_ups(session, now)
    settings.put(session, "policy", dict(settings.DEFAULTS["policy"]))
    session.commit()
    return profile
