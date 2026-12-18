"""A demo has a working campaign but never accesses a mailbox."""

import pytest
from sqlalchemy import select

from conftest import NOW
from invisibilia import demo, engine, settings
from invisibilia.models import Broker, Profile, RequestStatus


@pytest.fixture
def seeded(session):
    for i in range(10):
        session.add(
            Broker(
                source="custom",
                source_key=f"demo-{i}",
                name=f"Fictional broker {i}",
                email=f"privacy@broker{i}.example",
            )
        )
    session.flush()
    return demo.seed(session, now=NOW)


def test_seed_creates_a_fictional_campaign_in_progress(session, seeded):
    assert session.scalars(select(Profile)).one().data["full_name"] == "Alex Example"
    assert settings.get(session, "demo")["enabled"] is True
    statuses = {request.status for request in seeded.requests}
    assert RequestStatus.DRAFT in statuses
    assert len(statuses) >= 3


def test_demo_tick_neither_polls_nor_sends_approved_mail(session, seeded, transport):
    draft = next(r for r in seeded.requests if r.status == RequestStatus.DRAFT)
    assert engine.approve_messages(session, [draft.messages[0].id], NOW) == 1

    def unexpected_poll(*args):
        pytest.fail("demo tick tried to read the inbox")

    summary = engine.tick(session, NOW, transport, poll=unexpected_poll)
    assert summary["sent"] == 0
    assert transport.sent == []

    # The approved message really is due. Only demo mode prevented delivery.
    settings.update(session, "demo", enabled=False)
    assert engine.tick(session, NOW, transport)["sent"] > 0
    assert transport.sent


def test_seed_refuses_an_existing_profile_without_changing_it(session, world):
    profile, _ = world
    original = dict(profile.data)
    before = {key: settings.get(session, key) for key in ("demo", "mail", "policy")}
    with pytest.raises(RuntimeError, match="empty instance"):
        demo.seed(session, now=NOW)
    assert session.scalars(select(Profile)).one() is profile
    assert profile.data == original
    assert not profile.requests
    assert {key: settings.get(session, key) for key in before} == before
