from __future__ import annotations

from datetime import timedelta

from conftest import NOW, reply
from invisibilia import digest, engine, settings
from invisibilia.mailer import RecipientRejected, TransportError
from invisibilia.models import RequestStatus as S

VERIFY = "To proceed, please verify your identity by replying with your state of residence."


def drafted(session, world):
    profile, brokers = world
    engine.start_campaign(session, profile, [b.id for b in brokers], NOW)
    session.commit()
    return profile


def sent_campaign(session, world, transport):
    profile = drafted(session, world)
    engine.approve_messages(session, [m.id for r in profile.requests for m in r.messages], NOW)
    engine.tick(session, NOW, transport)
    transport.sent.clear()
    return profile


def to_self(transport):
    return [m for m in transport.sent if m["To"] == "alex@example.org"]


def ask_to_verify(session, request, at):
    engine.ingest_email(session, reply(request, VERIFY), at)
    session.commit()
    assert request.status == S.ACTION_REQUIRED


def test_off_by_default(session, world, transport):
    drafted(session, world)
    assert engine.tick(session, NOW, transport)["digest"] == 0
    assert transport.sent == []


def test_nothing_is_sent_when_nothing_needs_attention(session, world, transport):
    settings.update(session, "policy", digest="daily")
    profile = drafted(session, world)
    engine.approve_messages(session, [m.id for r in profile.requests for m in r.messages], NOW)
    assert engine.tick(session, NOW, transport) == {
        "received": 0,
        "follow_ups": 0,
        "recurring": 0,
        "sent": 3,
        "digest": 0,
    }
    assert to_self(transport) == []


def test_digest_lists_brokers_and_statuses_but_nothing_personal(session, world, transport):
    settings.update(session, "policy", digest="daily")
    profile = drafted(session, world)
    assert engine.tick(session, NOW, transport)["digest"] == 1
    [message] = to_self(transport)
    body = message.get_content()
    assert message["Subject"] == "Invisibilia: 3 requests need you"
    assert message["From"] == "Alex Example <alex@example.org>"
    assert message["Auto-Submitted"] == "auto-generated"
    assert "Awaiting your approval: 3" in body
    assert "- Broker 1: Awaiting your approval" in body
    assert "Open Invisibilia on the machine it runs on" in body
    assert "Sample Street" not in body and "1990" not in body
    assert all(r.ref not in body and r.ref not in message["Subject"] for r in profile.requests)


def test_dashboard_url_is_used_when_set(session, world, transport):
    settings.update(
        session, "policy", digest="weekly", dashboard_url="https://invisibilia.home.example"
    )
    drafted(session, world)
    engine.tick(session, NOW, transport)
    assert (
        "Open Invisibilia: https://invisibilia.home.example" in to_self(transport)[0].get_content()
    )


def test_one_digest_per_period_and_unchanged_items_only_weekly(session, world, transport):
    settings.update(session, "policy", digest="daily")
    drafted(session, world)
    assert engine.tick(session, NOW, transport)["digest"] == 1
    assert engine.tick(session, NOW + timedelta(hours=6), transport)["digest"] == 0
    assert engine.tick(session, NOW + timedelta(days=2), transport)["digest"] == 0
    assert engine.tick(session, NOW + timedelta(days=6), transport)["digest"] == 0
    assert engine.tick(session, NOW + timedelta(days=7, minutes=-30), transport)["digest"] == 1


def test_new_items_come_first_and_trigger_the_next_digest(session, world, transport):
    settings.update(session, "policy", digest="daily")
    profile = sent_campaign(session, world, transport)
    first, second, _ = profile.requests
    ask_to_verify(session, first, NOW + timedelta(days=1))
    assert engine.tick(session, NOW + timedelta(days=1), transport)["digest"] == 1
    assert "1 request needs you" in to_self(transport)[0]["Subject"]

    ask_to_verify(session, second, NOW + timedelta(days=1, hours=2))
    assert engine.tick(session, NOW + timedelta(days=1, hours=3), transport)["digest"] == 0
    assert engine.tick(session, NOW + timedelta(days=2, minutes=-30), transport)["digest"] == 1
    body = to_self(transport)[1].get_content()
    new = body.index("New since the last digest:\n- Broker 2: Needs your action")
    assert new < body.index("Still open:\n- Broker 1: Needs your action")


def test_restart_does_not_resend(session, world, transport):
    settings.update(session, "policy", digest="daily")
    drafted(session, world)
    engine.tick(session, NOW, transport)
    session.close()
    assert engine.tick(session, NOW + timedelta(minutes=5), transport)["digest"] == 0
    assert len(to_self(transport)) == 1


def test_a_claim_left_by_a_crash_counts_as_sent(session, world, transport):
    settings.update(session, "policy", digest="daily")
    drafted(session, world)
    settings.update(session, "runtime", digest_claimed_at=(NOW - timedelta(minutes=5)).isoformat())
    assert engine.tick(session, NOW, transport)["digest"] == 0
    assert settings.get(session, "runtime")["digest_claimed_at"] != ""

    stale = NOW - timedelta(minutes=20)
    settings.update(session, "runtime", digest_claimed_at=stale.isoformat())
    assert engine.tick(session, NOW, transport)["digest"] == 0
    runtime = settings.get(session, "runtime")
    assert runtime["digest_claimed_at"] == ""
    assert runtime["digest_sent_at"] == stale.isoformat()
    assert to_self(transport) == []


def test_digest_counts_towards_the_daily_limit(session, world, transport):
    settings.update(session, "policy", digest="daily", daily_limit=2)
    profile = drafted(session, world)
    engine.approve_messages(session, [profile.requests[0].messages[0].id], NOW)
    summary = engine.tick(session, NOW, transport)
    assert (summary["digest"], summary["sent"]) == (1, 1)
    engine.approve_messages(session, [profile.requests[1].messages[0].id], NOW)
    assert engine.tick(session, NOW + timedelta(hours=1), transport)["sent"] == 0
    assert engine.tick(session, NOW + timedelta(hours=25), transport)["sent"] == 1


def test_a_full_daily_limit_holds_the_digest(session, world, transport):
    settings.update(session, "policy", digest="daily", daily_limit=3)
    profile = sent_campaign(session, world, transport)
    ask_to_verify(session, profile.requests[0], NOW + timedelta(hours=1))
    assert engine.tick(session, NOW + timedelta(hours=1), transport)["digest"] == 0
    assert engine.tick(session, NOW + timedelta(hours=25), transport)["digest"] == 1


def test_digest_goes_before_the_queue_and_keeps_the_gap(session, world, transport):
    settings.update(session, "policy", digest="daily", min_interval_seconds=60)
    profile = drafted(session, world)
    engine.approve_messages(session, [profile.requests[0].messages[0].id], NOW)
    summary = engine.tick(session, NOW, transport)
    assert (summary["digest"], summary["sent"]) == (1, 0)
    assert engine.tick(session, NOW + timedelta(seconds=61), transport)["sent"] == 1


def test_a_failed_send_backs_off_and_retries(session, world, transport):
    settings.update(session, "policy", digest="daily")
    drafted(session, world)
    transport.fail_with = TransportError("connection refused")
    assert engine.tick(session, NOW, transport)["digest"] == 0
    runtime = settings.get(session, "runtime")
    assert runtime["digest_claimed_at"] == "" and runtime["digest_sent_at"] == ""
    assert runtime["mail_error"] == "connection refused"

    transport.fail_with = None
    assert engine.tick(session, NOW + timedelta(minutes=1), transport)["digest"] == 0
    assert engine.tick(session, NOW + timedelta(minutes=6), transport)["digest"] == 1
    assert settings.get(session, "runtime")["mail_error"] == ""


def refuse_own_address(monkeypatch):
    attempts, delivered = [], []

    class OwnAddressRefused:
        def __init__(self, mail):
            self.own_address = mail["from_email"]

        def send(self, email):
            if email["To"] == self.own_address:
                attempts.append(email)
                raise RecipientRejected("550 no such user")
            delivered.append(email)

    monkeypatch.setattr(engine, "SmtpTransport", OwnAddressRefused)
    monkeypatch.setattr(digest, "SmtpTransport", OwnAddressRefused)
    return attempts, delivered


def test_a_refused_own_address_does_not_hold_up_broker_emails(session, world, monkeypatch):
    attempts, delivered = refuse_own_address(monkeypatch)
    settings.update(session, "policy", digest="daily", min_interval_seconds=60)
    profile = drafted(session, world)
    engine.approve_messages(session, [r.messages[0].id for r in profile.requests[:2]], NOW)
    for minute in range(0, 3 * 24 * 60, 5):
        engine.tick(session, NOW + timedelta(minutes=minute))
    assert len(delivered) == 2
    assert len(attempts) == 4
    runtime = settings.get(session, "runtime")
    assert not runtime.get("mail_backoff_until") and not runtime["mail_error"]
    assert runtime["digest_error"] == "550 no such user"
    assert runtime["digest_claimed_at"] == runtime["digest_sent_at"] == ""


def test_an_accepted_digest_clears_the_refusal(session, world, transport):
    settings.update(session, "policy", digest="daily")
    drafted(session, world)
    transport.fail_with = RecipientRejected("550 no such user")
    assert engine.tick(session, NOW, transport)["digest"] == 0
    transport.fail_with = None
    assert engine.tick(session, NOW + timedelta(hours=22), transport)["digest"] == 0
    assert engine.tick(session, NOW + timedelta(hours=23), transport)["digest"] == 1
    runtime = settings.get(session, "runtime")
    assert runtime["digest_refused_at"] == runtime["digest_error"] == ""


def test_never_sent_in_demo_mode(session, world, transport):
    settings.update(session, "policy", digest="daily")
    settings.update(session, "demo", enabled=True)
    drafted(session, world)
    engine.tick(session, NOW, transport)
    assert transport.sent == []


def test_a_mailbox_is_required(session, world, transport):
    settings.update(session, "policy", digest="daily")
    settings.update(session, "mail", smtp_host="")
    drafted(session, world)
    assert digest.send_digest(session, NOW, transport) == 0


def test_the_digest_arriving_in_the_inbox_is_not_filed(session, world, transport):
    settings.update(session, "policy", digest="daily")
    drafted(session, world)
    engine.tick(session, NOW, transport)
    raw = to_self(transport)[0].as_bytes()
    assert engine.ingest_email(session, raw, NOW + timedelta(minutes=1)) is None


def test_long_lists_are_cut(session, world, transport, monkeypatch):
    monkeypatch.setattr(digest, "MAX_LISTED", 2)
    settings.update(session, "policy", digest="daily")
    drafted(session, world)
    engine.tick(session, NOW, transport)
    body = to_self(transport)[0].get_content()
    assert "- Broker 2: Awaiting your approval\n- and 1 more" in body
    assert "Broker 3" not in body


def test_archived_profiles_and_cancelled_requests_are_left_out(session, world, transport):
    settings.update(session, "policy", digest="daily")
    profile = drafted(session, world)
    engine.set_status(session, profile.requests[0], S.CANCELLED, NOW)
    session.commit()
    engine.tick(session, NOW, transport)
    assert to_self(transport)[0]["Subject"] == "Invisibilia: 2 requests need you"

    profile.archived = True
    session.commit()
    assert engine.tick(session, NOW + timedelta(days=8), transport)["digest"] == 0


def test_reminder_drafts_and_replies_to_check_have_their_own_labels(session, world, transport):
    settings.update(session, "policy", digest="weekly")
    profile = sent_campaign(session, world, transport)
    profile.requests[2].needs_review = True
    session.commit()
    assert engine.tick(session, NOW + timedelta(days=1), transport)["digest"] == 1
    assert "- Broker 3: Reply needs checking" in to_self(transport)[0].get_content()

    summary = engine.tick(session, NOW + timedelta(days=46), transport)
    assert (summary["follow_ups"], summary["digest"]) == (3, 1)
    body = to_self(transport)[1].get_content()
    assert "Reminder awaiting your approval: 3" in body
    assert "- Broker 3: Reminder awaiting your approval" in body
