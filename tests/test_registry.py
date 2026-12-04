from __future__ import annotations

import csv

import pytest
from sqlalchemy import select

from invisibilia import registry
from invisibilia.models import Broker
from invisibilia.regulations import (
    CCPA,
    GDPR,
    GENERIC,
    UK_GDPR,
    regulation_by_id,
    regulation_for,
)

HEAD = [
    "Broker ID",
    "Data broker name:",
    "Doing Business As (DBA), if applicable:",
    "Data broker primary website:",
    "Data broker primary contact email address:",
    "Data broker primary phone number: [optional]",
    "Data broker primary street address:",
    "Data broker city:",
    "Data broker state:",
    "Data broker zip code:",
    "Data broker country:",
    "Data broker's primary website that contains details on how consumers can exercise their CA Consumer Privacy rights:",
    "Data broker collects personal information of minors:",
    "Data broker collects consumers' precise geolocation",
    "Data broker shared or sold consumers’ data to law enforcement in the past year, except when required by subpoena or court order",
    "Requests to delete - Total requests received",
    "Requests to delete - Total requests received - Complied in whole",
    "Requests to delete - Total requests received - Denied",
    "Requests to delete - The number of days to respond substantively to a request to delete in 2024 - Median",
]


def _write(path, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEAD)
        writer.writerows(rows)


ROW_A = [
    "1",
    "Acme Data, Inc.",
    "AcmeFind",
    "www.acme.example",
    " Privacy@Acme.example ",
    "5550100",
    "1 Main St",
    "Springfield",
    "CA",
    "90000",
    "UNITED STATES",
    "acme.example/optout; https://acme.example/privacy",
    "Yes",
    "Yes",
    "No",
    "1,200",
    "1100",
    "100",
    "12",
]
ROW_B = [
    "2",
    "Beta Lists LLC",
    "",
    "https://beta.example",
    "dpo@beta.example",
    "",
    "",
    "",
    "",
    "",
    "CANADA",
    "https://beta.example/rights",
    "No",
    "No",
    "Yes",
    "0",
    "0",
    "0",
    "0",
]
ROW_BAD = [
    "3",
    "No Email Co",
    "",
    "https://x.example",
    "see website",
    "",
    "",
    "",
    "",
    "",
    "",
    "",
    "No",
    "No",
    "No",
    "",
    "",
    "",
    "",
]


def test_parse_normalises_and_skips_unusable_rows(tmp_path):
    path = tmp_path / "registry.csv"
    _write(path, [ROW_A, ROW_B, ROW_BAD])
    brokers = registry.parse_ca_registry(path)
    assert [b["name"] for b in brokers] == ["Acme Data, Inc.", "Beta Lists LLC"]
    acme = brokers[0]
    assert acme["email"] == "privacy@acme.example"
    assert acme["website"] == "https://www.acme.example"
    assert acme["rights_urls"] == ["https://acme.example/optout", "https://acme.example/privacy"]
    assert acme["flags"] == ["minors", "precise_geolocation"]
    assert acme["stats"] == {
        "delete_requests": 1200,
        "delete_complied": 1100,
        "delete_denied": 100,
        "delete_median_days": 12,
    }
    assert acme["country"] == "United States"
    assert brokers[1]["flags"] == ["sold_to_law_enforcement"]


def test_parse_rejects_unrelated_files(tmp_path):
    path = tmp_path / "other.csv"
    path.write_text("name,amount\nx,1\n")
    with pytest.raises(ValueError):
        registry.parse_ca_registry(path)


def test_sync_keeps_user_choices_and_flags_departed_brokers(session, tmp_path):
    path = tmp_path / "registry.csv"
    _write(path, [ROW_A, ROW_B])
    payload = registry.build_payload(
        registry.parse_ca_registry(path), edition="t", retrieved="2026-01-01"
    )
    assert registry.sync_brokers(session, payload) == {"added": 2, "updated": 0, "removed": 0}

    acme = session.scalars(select(Broker).where(Broker.name == "Acme Data, Inc.")).one()
    acme.enabled = False
    acme.email_override = "new@acme.example"
    acme.notes = "they moved"

    changed = [*ROW_A]
    changed[4] = "privacy-team@acme.example"
    _write(path, [changed])
    payload = registry.build_payload(
        registry.parse_ca_registry(path), edition="t2", retrieved="2026-06-01"
    )
    assert registry.sync_brokers(session, payload) == {"added": 0, "updated": 1, "removed": 1}
    assert acme.email == "privacy-team@acme.example"
    assert (acme.enabled, acme.email_override, acme.notes) == (
        False,
        "new@acme.example",
        "they moved",
    )
    assert acme.contact_email == "new@acme.example"
    beta = session.scalars(select(Broker).where(Broker.name == "Beta Lists LLC")).one()
    assert beta.in_registry is False


def test_bundled_registry_is_well_formed():
    payload = registry.load_bundled()
    brokers = payload["brokers"]
    assert len(brokers) > 500
    assert payload["source"]["url"].startswith("https://cppa.ca.gov/")
    keys = [b["key"] for b in brokers]
    assert len(keys) == len(set(keys))
    for broker in brokers:
        assert registry.EMAIL_RE.match(broker["email"]), broker["name"]
        assert broker["website"].startswith(("http://", "https://")), broker["name"]
        assert all(u.startswith(("http://", "https://")) for u in broker["rights_urls"])
        assert set(broker["flags"]) <= set(registry.FLAG_LABELS)


@pytest.mark.parametrize(
    ("country", "region", "expected"),
    [
        ("DE", "", "gdpr"),
        ("NO", "", "gdpr"),
        ("GB", "", "uk_gdpr"),
        ("US", "CA", "ccpa"),
        ("US", "TX", "us_tx"),
        ("US", "NY", "us_generic"),
        ("CA", "", "pipeda"),
        ("BR", "", "lgpd"),
        ("JP", "", "generic"),
        ("", "", "generic"),
    ],
)
def test_regulation_selection(country, region, expected):
    reg = regulation_for(country, region)
    assert reg.id == expected
    assert regulation_by_id(reg.id).name == reg.name


def test_regulation_deadlines():
    assert (GDPR.deadline_days, UK_GDPR.deadline_days, CCPA.deadline_days) == (30, 30, 45)
    assert regulation_for("US", "IA").deadline_days == 90
    assert not GENERIC.binding and not regulation_for("US", "NY").binding
