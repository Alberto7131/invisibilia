from __future__ import annotations

from datetime import timedelta

from conftest import NOW, reply
from invisibilia import engine, settings
from invisibilia.mailer import RecipientRejected, TransportError
from invisibilia.models import MessageState
from invisibilia.models import RequestStatus as S


def _campaign(session, world, approve=True):
    profile, brokers = world
    assert engine.start_campaign(session, profile, [b.id for b in brokers], NOW) == 3
    if approve:
        ids = [m.id for r in profile.requests for m in r.messages]
        assert engine.approve_messages(session, ids, NOW) == 3
    return profile, brokers


def test_campaign_needs_approval_before_anything_is_sent(session, world, transport):
    profile, _ = _campaign(session, world, approve=False)
    assert {r.status for r in profile.requests} == {S.DRAFT}
    engine.tick(session, NOW, transport)
    assert transport.sent == []


def test_letter_contains_only_disclosed_details(session, world):
    profile, _ = _campaign(session, world, approve=False)
    body = profile.requests[0].messages[0].body
    assert "Alex Example" in body and "alex@example.org" in body and "1 Sample Street" in body
    assert "555 0100" not in body and "1990-01-01" not in body  # not disclosed by default
    assert "§ 1798.105" in body  # California resident -> CCPA
    assert profile.requests[0].ref in body


def test_send_sets_deadline_and_respects_daily_limit(session, world, transport):
    profile, _ = _campaign(session, world)
    settings.update(session, "policy", daily_limit=2)
    assert engine.tick(session, NOW, transport)["sent"] == 2
    assert engine.tick(session, NOW + timedelta(hours=1), transport)["sent"] == 0
    assert engine.tick(session, NOW + timedelta(hours=25), transport)["sent"] == 1
    sent = [r for r in profile.requests if r.status == S.SENT]
    assert len(sent) == 3
    assert sent[0].due_at == sent[0].sent_at + timedelta(days=45)
    assert transport.sent[0]["To"] == "privacy@broker1.example"
    assert transport.sent[0]["From"] == "Alex Example <alex@example.org>"


def test_min_interval_spaces_out_emails(session, world, transport):
    _campaign(session, world)
    settings.update(session, "policy", min_interval_seconds=60)
    assert engine.tick(session, NOW, transport)["sent"] == 1
    assert engine.tick(session, NOW + timedelta(seconds=30), transport)["sent"] == 0
    assert engine.tick(session, NOW + timedelta(seconds=61), transport)["sent"] == 1


def test_no_duplicate_requests_for_the_same_broker(session, world):
    profile, brokers = _campaign(session, world)
    assert engine.start_campaign(session, profile, [b.id for b in brokers], NOW) == 0


def test_confirmation_reply_completes_request(session, world, transport):
    profile, _ = _campaign(session, world)
    engine.tick(session, NOW, transport)
    request = profile.requests[0]
    raw = reply(
        request,
        "Hello,\n\nYour personal information has been deleted from our systems.\n\nPrivacy Team",
    )
    stored = engine.ingest_email(session, raw, NOW + timedelta(days=3))
    assert stored is not None and stored.classification == "completed"
    assert request.status == S.COMPLETED and request.completed_at is not None
    # The same email arriving twice is stored once.
    assert engine.ingest_email(session, raw, NOW + timedelta(days=4)) is None


def test_reply_is_matched_by_reference_when_threading_is_lost(session, world, transport):
    profile, _ = _campaign(session, world)
    engine.tick(session, NOW, transport)
    request = profile.requests[1]
    raw = reply(
        request,
        "We could not find any records matching the details you provided.",
        subject=f"[Ticket 8812] {request.ref}",
        sender="support@helpdesk-vendor.example",
        threaded=False,
    )
    assert engine.ingest_email(session, raw, NOW) is not None
    assert request.status == S.NO_DATA


def test_reply_is_matched_by_sender_domain(session, world, transport):
    profile, _ = _campaign(session, world)
    engine.tick(session, NOW, transport)
    request = profile.requests[2]
    raw = reply(
        request,
        "Thank you for contacting us. We have received your request.",
        subject="Your privacy request",
        sender="no-reply@mail.broker3.example",
        threaded=False,
    )
    assert engine.ingest_email(session, raw, NOW) is not None
    assert request.status == S.ACKNOWLEDGED


def test_unrelated_mail_is_ignored_and_not_stored(session, world, transport):
    profile, _ = _campaign(session, world)
    engine.tick(session, NOW, transport)
    raw = reply(
        profile.requests[0],
        "Lunch on Friday?",
        subject="Lunch",
        sender="friend@gmail.com",
        threaded=False,
    )
    assert engine.ingest_email(session, raw, NOW) is None
    assert all(len(r.messages) == 1 for r in profile.requests)


def test_quoted_original_does_not_confuse_the_classifier(session, world, transport):
    profile, _ = _campaign(session, world)
    engine.tick(session, NOW, transport)
    request = profile.requests[0]
    quoted = "\n".join("> " + line for line in request.messages[0].body.splitlines())
    raw = reply(
        request,
        f"To proceed, please verify your identity by replying with your state of residence.\n\nOn Mon, 2 Mar 2026 Alex wrote:\n{quoted}",
    )
    engine.ingest_email(session, raw, NOW)
    assert request.status == S.ACTION_REQUIRED


def test_bounce_marks_request_undeliverable(session, world, transport):
    profile, _ = _campaign(session, world)
    engine.tick(session, NOW, transport)
    request = profile.requests[0]
    raw = reply(
        request,
        f"Delivery to the following recipient failed permanently: {request.recipient}\n\n--- Original message ---\nSubject: {request.messages[0].subject}",
        subject="Undeliverable: Request to delete my personal data",
        sender="MAILER-DAEMON@mx.example.net",
        threaded=False,
    )
    engine.ingest_email(session, raw, NOW)
    assert request.status == S.BOUNCED


def test_follow_ups_then_overdue(session, world, transport):
    profile, _ = _campaign(session, world)
    settings.update(session, "policy", approval="auto")
    engine.tick(session, NOW, transport)
    assert len(transport.sent) == 3

    later = NOW + timedelta(days=46)
    summary = engine.tick(session, later, transport)
    assert summary["follow_ups"] == 3 and summary["sent"] == 3
    reminder = transport.sent[-1]
    assert reminder["Subject"].startswith("Reminder:")
    assert reminder["In-Reply-To"] == profile.requests[2].messages[0].message_id
    assert all(r.follow_ups == 1 and r.status == S.SENT for r in profile.requests)

    engine.tick(session, later + timedelta(days=15), transport)  # second reminder
    assert all(r.follow_ups == 2 for r in profile.requests)
    engine.tick(session, later + timedelta(days=30), transport)  # reminders exhausted
    assert {r.status for r in profile.requests} == {S.OVERDUE}
    assert len(transport.sent) == 9


def test_resolved_requests_repeat_after_recurrence_period(session, world, transport):
    profile, _ = _campaign(session, world)
    engine.tick(session, NOW, transport)
    first = profile.requests[0]
    engine.set_status(session, first, S.COMPLETED, NOW + timedelta(days=5))
    assert engine.tick(session, NOW + timedelta(days=60), transport)["recurring"] == 0
    assert engine.tick(session, NOW + timedelta(days=96), transport)["recurring"] == 1
    again = [r for r in profile.requests if r.broker_id == first.broker_id and r.cycle == 2]
    assert len(again) == 1 and again[0].status == S.DRAFT
    # ...and only once.
    assert engine.tick(session, NOW + timedelta(days=97), transport)["recurring"] == 0


def test_refused_recipient_is_reported_not_retried(session, world, transport):
    profile, _ = _campaign(session, world)
    transport.fail_with = RecipientRejected("550 no such user")
    engine.tick(session, NOW, transport)
    assert {r.status for r in profile.requests} == {S.BOUNCED}
    assert all(r.messages[0].state == MessageState.FAILED for r in profile.requests)


def test_server_failure_keeps_mail_queued_and_backs_off(session, world, transport):
    profile, _ = _campaign(session, world)
    transport.fail_with = TransportError("connection refused")
    engine.tick(session, NOW, transport)
    assert all(r.messages[0].state == MessageState.QUEUED for r in profile.requests)
    runtime = settings.get(session, "runtime")
    assert "connection refused" in runtime["mail_error"] and runtime["mail_backoff_until"]
    transport.fail_with = None
    engine.tick(session, NOW + timedelta(minutes=1), transport)
    assert settings.get(session, "runtime")["mail_error"] == ""


def test_manual_send_and_cancel(session, world):
    profile, _ = _campaign(session, world, approve=False)
    a, b, _c = profile.requests
    engine.mark_sent_manually(session, a.messages[0], NOW)
    assert a.status == S.SENT and a.due_at is not None
    engine.discard_message(session, b.messages[0], NOW)
    assert b.status == S.CANCELLED and b.messages == []


def test_an_email_is_never_sent_twice_by_overlapping_senders(session, world, transport):
    profile, _ = _campaign(session, world)

    class Reentrant:
        """While one send is in flight, a second sender runs over the same queue."""

        def __init__(self):
            self.recipients = []

        def send(self, email):
            self.recipients.append(email["To"])
            if len(self.recipients) == 1:
                engine.send_due(session, NOW, transport)

    outer = Reentrant()
    engine.send_due(session, NOW, outer)
    everything = outer.recipients + [m["To"] for m in transport.sent]
    assert sorted(everything) == sorted(r.recipient for r in profile.requests)


def test_a_claim_left_by_a_crashed_sender_is_retried(session, world, transport):
    profile, _ = _campaign(session, world)
    stuck = profile.requests[0].messages[0]
    stuck.state = MessageState.SENDING
    stuck.claimed_at = NOW
    session.flush()
    engine.send_due(session, NOW + timedelta(minutes=5), transport)
    assert len(transport.sent) == 2  # still claimed: left alone
    engine.send_due(session, NOW + timedelta(minutes=20), transport)
    assert len(transport.sent) == 3 and stuck.state == MessageState.SENT
