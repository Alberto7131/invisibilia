"""The broker registry: importing public registries and syncing them to the database.

The bundled list is generated from the California Data Broker Registry, a
public record in which every data broker doing business in California must
list a contact address and a page explaining how to exercise privacy rights.
Contact details are taken verbatim from that record; nothing is guessed.
"""

from __future__ import annotations

import csv
import json
import re
from importlib import resources
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Broker, utcnow

CA_SOURCE = "ca-registry"
CA_REGISTRY_URL = "https://cppa.ca.gov/data_broker_registry/"

EMAIL_RE = re.compile(r"^[^@\s,;<>()]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_HOST_RE = re.compile(r"^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+(/\S*)?$")

# Substring of the registry's column heading -> flag we record for the broker.
FLAG_COLUMNS = {
    "personal information of minors": "minors",
    "account logins": "account_logins",
    "government": "government_ids",  # "government-issued identification numbers"
    "citizenship": "citizenship",
    "union membership": "union_membership",
    "sexual orientation": "sexual_orientation",
    "gender identity": "gender_identity",
    "biometric": "biometric",
    "precise geolocation": "precise_geolocation",
    "reproductive health": "reproductive_health",
    "foreign actor": "sold_to_foreign_actor",
    "federal government": "sold_to_federal_government",
    "other state governments": "sold_to_state_governments",
    "law enforcement": "sold_to_law_enforcement",
    "genai": "sold_to_ai_developers",
    "regulated by the federal fair credit reporting act": "fcra_regulated",
}

FLAG_LABELS = {
    "minors": "Children's data",
    "account_logins": "Account logins",
    "government_ids": "Government ID numbers",
    "citizenship": "Citizenship & immigration status",
    "union_membership": "Union membership",
    "sexual_orientation": "Sexual orientation",
    "gender_identity": "Gender identity",
    "biometric": "Biometric data",
    "precise_geolocation": "Precise location",
    "reproductive_health": "Reproductive health data",
    "sold_to_foreign_actor": "Sold to foreign actors",
    "sold_to_federal_government": "Sold to federal government",
    "sold_to_state_governments": "Sold to state governments",
    "sold_to_law_enforcement": "Sold to law enforcement",
    "sold_to_ai_developers": "Sold to AI developers",
    "fcra_regulated": "Credit reporting (FCRA)",
}

# Flags describing especially sensitive categories of collected data.
SENSITIVE_FLAGS = (
    "minors",
    "account_logins",
    "government_ids",
    "citizenship",
    "union_membership",
    "sexual_orientation",
    "gender_identity",
    "biometric",
    "precise_geolocation",
    "reproductive_health",
)


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("\xa0", " ")).strip()


def _norm_heading(value: str) -> str:
    text = _clean(value).lower()
    return text.replace("‑", "-").replace("’", "'")


def _as_url(value: str) -> str:
    value = _clean(value).strip(".,")
    if not value or " " in value:
        return ""
    if re.match(r"^https?://", value, re.I):
        return value
    if _HOST_RE.match(value):
        return "https://" + value
    return ""


def _split_urls(value: str) -> list[str]:
    urls: list[str] = []
    for part in re.split(r"[;,\s]+", value.replace("\xa0", " ")):
        url = _as_url(part)
        if url and url not in urls:
            urls.append(url)
    return urls


def _int(value: str) -> int | None:
    value = _clean(value).replace(",", "")
    try:
        return int(float(value))
    except ValueError:
        return None


def _country(value: str) -> str:
    if value.upper().replace(".", "") in {"USA", "US", "UNITED STATES OF AMERICA"}:
        return "United States"
    return value.title()


def source_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def parse_ca_registry(path: Path | str) -> list[dict[str, Any]]:
    """Parse a California Data Broker Registry CSV (2025 or 2026 layout)."""
    with open(path, newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.reader(handle))

    header_index = next(
        (i for i, row in enumerate(rows[:5]) if any("contact email" in c.lower() for c in row)),
        None,
    )
    if header_index is None:
        raise ValueError("Not a recognised data broker registry file: no contact email column.")
    headings = [_norm_heading(c) for c in rows[header_index]]

    def find(*needles: str) -> int | None:
        for index, heading in enumerate(headings):
            if all(n in heading for n in needles):
                return index
        return None

    col = {
        "name": find("data broker", "name"),
        "dba": find("doing business as"),
        "website": find("primary website:"),
        "email": find("contact email"),
        "phone": find("phone number"),
        "street": find("street address"),
        "city": find("data broker", "city"),
        "state": find("data broker", "state:"),
        "zip": find("zip code"),
        "country": find("data broker country"),
        "rights": find("exercise their"),
        "del_received": find("requests to delete - total requests received"),
        "del_whole": find("requests to delete", "complied in whole"),
        "del_denied": find("requests to delete", "denied"),
        "del_median": find("substantively to a request to delete", "median"),
    }
    if col["del_received"] is None:  # 2025 layout
        col["del_received"] = find("number of requests to delete received")
        col["del_whole"] = find("requests to delete complied with in whole")
        col["del_denied"] = find("requests to delete denied")
        col["del_median"] = find("median number of days", "request to delete")
    if col["name"] is None or col["email"] is None:
        raise ValueError("Registry file is missing the broker name or email column.")
    flag_cols = {
        flag: index for needle, flag in FLAG_COLUMNS.items() if (index := find(needle)) is not None
    }

    def cell(row: list[str], key: str) -> str:
        index = col.get(key)
        return _clean(row[index]) if index is not None and index < len(row) else ""

    brokers: dict[str, dict[str, Any]] = {}
    for row in rows[header_index + 1 :]:
        name = cell(row, "name")
        email = cell(row, "email").lower()
        if not name or not EMAIL_RE.match(email):
            continue
        website = _as_url(cell(row, "website").split(";")[0])
        address = ", ".join(
            p
            for p in (cell(row, "street"), cell(row, "city"), cell(row, "state"), cell(row, "zip"))
            if p
        )
        stats = {
            "delete_requests": _int(cell(row, "del_received")),
            "delete_complied": _int(cell(row, "del_whole")),
            "delete_denied": _int(cell(row, "del_denied")),
            "delete_median_days": _int(cell(row, "del_median")),
        }
        key = source_key(name)
        brokers[key] = {
            "key": key,
            "name": name,
            "dba": cell(row, "dba"),
            "website": website,
            "email": email,
            "rights_urls": _split_urls(cell(row, "rights")),
            "phone": cell(row, "phone"),
            "address": address,
            "country": _country(cell(row, "country")),
            "flags": sorted(
                flag
                for flag, index in flag_cols.items()
                if index < len(row) and _clean(row[index]).lower() == "yes"
            ),
            "stats": {k: v for k, v in stats.items() if v is not None},
        }
    return sorted(brokers.values(), key=lambda b: b["name"].lower())


def build_payload(brokers: list[dict[str, Any]], *, edition: str, retrieved: str) -> dict[str, Any]:
    return {
        "source": {
            "id": CA_SOURCE,
            "title": "California Data Broker Registry",
            "publisher": "California Privacy Protection Agency",
            "url": CA_REGISTRY_URL,
            "edition": edition,
            "retrieved": retrieved,
        },
        "brokers": brokers,
    }


def load_bundled() -> dict[str, Any]:
    data = resources.files("invisibilia.data").joinpath("brokers.ca-registry.json")
    return json.loads(data.read_text(encoding="utf-8"))


def sync_brokers(session: Session, payload: dict[str, Any]) -> dict[str, int]:
    """Insert or refresh registry brokers, keeping the user's own settings.

    Never touches `enabled`, `email_override`, or `notes`. Brokers that left
    the registry are kept (their history matters) but marked as such.
    """
    source = payload["source"]["id"]
    existing = {
        b.source_key: b for b in session.scalars(select(Broker).where(Broker.source == source))
    }
    seen: set[str] = set()
    added = updated = 0
    for item in payload["brokers"]:
        seen.add(item["key"])
        broker = existing.get(item["key"])
        if broker is None:
            broker = Broker(source=source, source_key=item["key"], name=item["name"])
            session.add(broker)
            added += 1
        else:
            updated += 1
        broker.name = item["name"]
        broker.dba = item.get("dba", "")
        broker.website = item.get("website", "")
        broker.email = item["email"]
        broker.rights_urls = item.get("rights_urls", [])
        broker.phone = item.get("phone", "")
        broker.address = item.get("address", "")
        broker.country = item.get("country", "")
        broker.flags = item.get("flags", [])
        broker.stats = item.get("stats", {})
        broker.in_registry = True
        broker.updated_at = utcnow()
    removed = 0
    for key, broker in existing.items():
        if key not in seen and broker.in_registry:
            broker.in_registry = False
            removed += 1
    session.flush()
    return {"added": added, "updated": updated, "removed": removed}
