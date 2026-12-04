"""Sending and reading mail against real sockets (local test servers)."""

from __future__ import annotations

import socket
from datetime import timedelta

import pytest
from aiosmtpd.controller import Controller

from conftest import NOW, reply
from fake_imap import FakeImapServer
from invisibilia import engine, inbox, settings
from invisibilia.mailer import RecipientRejected, SmtpTransport, TransportError, build_email
from invisibilia.models import MailboxCursor
from invisibilia.models import RequestStatus as S


class Catcher:
    def __init__(self):
        self.envelopes = []

    async def handle_RCPT(self, server, session, envelope, address, rcpt_options):
        if address.startswith("gone@"):
            return "550 5.1.1 No such user"
        envelope.rcpt_tos.append(address)
        return "250 OK"

    async def handle_DATA(self, server, session, envelope):
        self.envelopes.append(envelope)
        return "250 Message accepted"


@pytest.fixture
def smtp():
    catcher = Catcher()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    controller = Controller(catcher, hostname="127.0.0.1", port=port)
    controller.start()
    mail = {
        "from_name": "Alex Example",
        "from_email": "alex@example.org",
        "smtp_host": "127.0.0.1",
        "smtp_port": port,
        "smtp_security": "none",
        "smtp_username": "",
    }
    yield mail, catcher
    controller.stop()


def test_smtp_send_and_refused_recipient(smtp):
    mail, catcher = smtp
    transport = SmtpTransport(mail, timeout=5)
    transport.check()
    message = build_email(
        mail=mail,
        to_addr="privacy@broker.example",
        subject="Deletion [INV-ABCD2345]",
        body="Héllo – please delete.\n",
        message_id="<one@example.org>",
    )
    transport.send(message)
    assert catcher.envelopes[0].rcpt_tos == ["privacy@broker.example"]
    assert b"Message-ID: <one@example.org>" in catcher.envelopes[0].original_content

    refused = build_email(
        mail=mail,
        to_addr="gone@broker.example",
        subject="x",
        body="y",
        message_id="<two@example.org>",
    )
    with pytest.raises(RecipientRejected):
        transport.send(refused)


def test_smtp_unreachable_server_is_a_transport_error():
    mail = {
        "from_email": "a@example.org",
        "smtp_host": "127.0.0.1",
        "smtp_port": 1,
        "smtp_security": "none",
    }
    with pytest.raises(TransportError):
        SmtpTransport(mail, timeout=2).check()


def test_full_cycle_over_real_smtp_and_imap(session, world, smtp):
    mail, catcher = smtp
    profile, brokers = world
    settings.update(session, "mail", **mail)
    settings.update(session, "policy", approval="auto")
    engine.start_campaign(session, profile, [b.id for b in brokers], NOW)
    assert engine.tick(session, NOW)["sent"] == 3
    assert len(catcher.envelopes) == 3
    first, second, third = profile.requests

    inbox_messages = {
        1: reply(
            first, "Lunch on Friday?", subject="Lunch", sender="friend@gmail.com", threaded=False
        ),
        2: reply(first, "Your personal information has been deleted."),
        3: reply(
            second,
            "We could not find any records for you.",
            subject=f"Case 77 {second.ref}",
            sender="desk@vendor.example",
            threaded=False,
        ),
        4: reply(
            third,
            "Thank you for contacting us. We will respond within 45 days.",
            subject="Auto reply",
            sender="noreply@broker3.example",
            threaded=False,
        ),
    }
    with FakeImapServer(inbox_messages) as server:
        settings.update(
            session,
            "mail",
            imap_enabled=True,
            imap_host="127.0.0.1",
            imap_port=server.port,
            imap_security="none",
            imap_username="alex",
            imap_password="secret",
            imap_folder="INBOX",
        )
        later = NOW + timedelta(days=2)
        assert inbox.check(settings.get(session, "mail")) == 4
        assert engine.tick(session, later)["received"] == 3
        assert (first.status, second.status, third.status) == (
            S.COMPLETED,
            S.NO_DATA,
            S.ACKNOWLEDGED,
        )
        assert session.get(MailboxCursor, "INBOX").last_uid == 4
        # The mailbox was opened read-only and bodies were fetched with PEEK.
        assert any(c.upper().startswith("EXAMINE") for c in server.commands)
        assert not any("STORE" in c.upper() for c in server.commands)
        assert (
            sum("BODY.PEEK[]" in c for c in server.commands) == 3
        )  # the lunch email was never downloaded

        # Nothing new: polling again stores nothing and re-reads nothing.
        before = len(server.commands)
        assert engine.tick(session, later + timedelta(minutes=10))["received"] == 0
        assert not any("BODY.PEEK[]" in c for c in server.commands[before:])


def test_inbox_login_failure_is_reported_not_raised(session, world, transport):
    profile, brokers = world
    engine.start_campaign(session, profile, [brokers[0].id], NOW)
    engine.approve_messages(session, [profile.requests[0].messages[0].id], NOW)
    engine.tick(session, NOW, transport)
    with FakeImapServer({}, password="right") as server:
        settings.update(
            session,
            "mail",
            imap_enabled=True,
            imap_host="127.0.0.1",
            imap_port=server.port,
            imap_security="none",
            imap_username="alex",
            imap_password="wrong",
        )
        engine.tick(session, NOW + timedelta(hours=1), transport)
    assert "rejected the inbox login" in settings.get(session, "runtime")["inbox_error"]
