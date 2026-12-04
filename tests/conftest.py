from __future__ import annotations

from datetime import datetime
from email.message import EmailMessage

import pytest

from invisibilia import crypto, settings
from invisibilia.db import make_engine, make_session_factory
from invisibilia.models import Broker, Profile

NOW = datetime(2026, 3, 1, 9, 0, 0)

PROFILE_DATA = {
    "full_name": "Alex Example",
    "other_names": ["Alexandra Example"],
    "emails": ["alex@example.org"],
    "phones": ["+1 555 0100"],
    "address": {
        "line1": "1 Sample Street",
        "city": "Sacramento",
        "region": "CA",
        "postal_code": "95814",
        "country": "US",
    },
    "previous_addresses": [],
    "date_of_birth": "1990-01-01",
    "country": "US",
    "region": "CA",
    "disclose": {"address": True, "other_names": True, "phones": False, "date_of_birth": False},
    "agent_name": "",
}


class FakeTransport:
    def __init__(self):
        self.sent: list[EmailMessage] = []
        self.fail_with: Exception | None = None

    def send(self, email: EmailMessage) -> None:
        if self.fail_with:
            raise self.fail_with
        self.sent.append(email)


@pytest.fixture(autouse=True)
def _cipher():
    crypto.init_cipher(b"k" * 32)


@pytest.fixture
def session():
    engine = make_engine(":memory:")
    factory = make_session_factory(engine)
    with factory() as s:
        yield s


@pytest.fixture
def transport():
    return FakeTransport()


@pytest.fixture
def world(session):
    """A profile, three brokers and working mail settings."""
    profile = Profile(label="Alex", data=dict(PROFILE_DATA), is_self=True)
    brokers = [
        Broker(
            source="custom",
            source_key=f"b{i}",
            name=f"Broker {i}",
            email=f"privacy@broker{i}.example",
        )
        for i in range(1, 4)
    ]
    session.add_all([profile, *brokers])
    settings.update(
        session,
        "mail",
        from_email="alex@example.org",
        from_name="Alex Example",
        smtp_host="smtp.example.org",
    )
    settings.update(session, "policy", min_interval_seconds=0)
    session.flush()
    return profile, brokers


def reply(
    request,
    body: str,
    *,
    subject: str | None = None,
    sender: str | None = None,
    threaded: bool = True,
    **headers,
) -> bytes:
    """Build a raw reply email to a request's first message."""
    msg = EmailMessage()
    first = request.messages[0]
    msg["From"] = sender or request.recipient
    msg["To"] = "alex@example.org"
    msg["Subject"] = subject if subject is not None else "Re: " + first.subject
    msg["Message-ID"] = f"<reply-{abs(hash(body))}@{request.recipient.split('@')[1]}>"
    if threaded and first.message_id:
        msg["In-Reply-To"] = first.message_id
    for key, value in headers.items():
        msg[key.replace("_", "-")] = value
    msg.set_content(body)
    return msg.as_bytes()
