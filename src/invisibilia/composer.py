"""Turns a profile, a broker and a regulation into the text of an email."""

from __future__ import annotations

import secrets
from datetime import datetime
from typing import Any

from jinja2 import Environment, PackageLoader, StrictUndefined

from .models import Broker, Profile, RemovalRequest, RequestStatus
from .regulations import COUNTRIES, US_STATES, Regulation, regulation_by_id

_env = Environment(
    loader=PackageLoader("invisibilia", "letters"),
    autoescape=False,  # plain-text emails
    undefined=StrictUndefined,
    keep_trailing_newline=True,
)

REF_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # no look-alike characters
REF_PATTERN = r"INV-[23456789A-HJ-NP-Z]{8}"


def new_ref() -> str:
    return "INV-" + "".join(secrets.choice(REF_ALPHABET) for _ in range(8))


def format_address(addr: dict[str, str]) -> str:
    region = addr.get("region", "")
    country = addr.get("country", "")
    parts = [
        addr.get("line1", ""),
        addr.get("line2", ""),
        " ".join(p for p in (addr.get("postal_code", ""), addr.get("city", "")) if p)
        if country not in ("US", "CA", "GB", "AU")
        else ", ".join(
            p
            for p in (
                addr.get("city", ""),
                " ".join(p for p in (region, addr.get("postal_code", "")) if p),
            )
            if p
        ),
        COUNTRIES.get(country, country) if country and country != "ZZ" else "",
    ]
    return ", ".join(p.strip() for p in parts if p and p.strip())


def identity_lines(data: dict[str, Any]) -> list[tuple[str, str]]:
    """The identifying details a broker gets: only what the user chose to disclose."""
    disclose = data.get("disclose", {})
    lines: list[tuple[str, str]] = [("Full name", data.get("full_name", ""))]
    if disclose.get("other_names", True) and data.get("other_names"):
        lines.append(("Also known as", "; ".join(data["other_names"])))
    emails = data.get("emails") or []
    if emails:
        lines.append(("Email address" + ("es" if len(emails) > 1 else ""), ", ".join(emails)))
    if disclose.get("address", True):
        current = format_address(data.get("address") or {})
        if current:
            lines.append(("Postal address", current))
        if data.get("previous_addresses"):
            lines.append(("Previous addresses", "; ".join(data["previous_addresses"])))
    if disclose.get("phones", False) and data.get("phones"):
        lines.append(("Phone", ", ".join(data["phones"])))
    if disclose.get("date_of_birth", False) and data.get("date_of_birth"):
        lines.append(("Date of birth", data["date_of_birth"]))
    return [(label, value) for label, value in lines if value]


def _common(profile: Profile, broker: Broker, reg: Regulation, ref: str) -> dict[str, Any]:
    data = profile.data
    return {
        "broker_name": broker.name,
        "reg": reg,
        "ref": ref,
        "identity": identity_lines(data),
        "full_name": data.get("full_name", ""),
        "agent_name": "" if profile.is_self else data.get("agent_name", ""),
    }


def compose_initial(profile: Profile, broker: Broker, reg: Regulation, ref: str) -> tuple[str, str]:
    name = profile.data.get("full_name", "")
    subject = f"Request to delete my personal data - {name} [{ref}]"
    body = _env.get_template("initial.txt.j2").render(
        **_common(profile, broker, reg, ref),
        in_ca_registry=broker.source == "ca-registry" and broker.in_registry,
    )
    return subject, _tidy(body)


_ORDINALS = {1: "first", 2: "second", 3: "third", 4: "fourth"}


def compose_follow_up(
    request: RemovalRequest, *, number: int, grace_days: int, now: datetime
) -> tuple[str, str]:
    profile, broker = request.profile, request.broker
    reg = regulation_by_id(request.regulation)
    name = profile.data.get("full_name", "")
    sent = request.sent_at or request.created_at
    subject = f"Reminder: request to delete my personal data - {name} [{request.ref}]"
    body = _env.get_template("follow_up.txt.j2").render(
        **_common(profile, broker, reg, request.ref),
        sent_on=_date(sent),
        days_elapsed=(now - sent).days,
        follow_up_number=number,
        ordinal=_ORDINALS.get(number, f"{number}th"),
        grace_days=grace_days,
    )
    return subject, _tidy(body)


def compose_complaint(request: RemovalRequest) -> str:
    """Draft text for a complaint to the regulator. The user sends this themselves."""
    reg = regulation_by_id(request.regulation)
    if request.status == RequestStatus.REJECTED:
        outcome = "They have refused my request without a valid reason."
    else:
        outcome = "I have not received a substantive response."
    body = _env.get_template("complaint.txt.j2").render(
        reg=reg,
        broker_name=request.broker.name,
        broker_website=request.broker.website,
        recipient=request.recipient,
        sent_on=_date(request.sent_at or request.created_at),
        reminders={0: "", 1: "once", 2: "twice"}.get(
            request.follow_ups, f"{request.follow_ups} times"
        ),
        outcome=outcome,
        ref=request.ref,
        full_name=request.profile.data.get("full_name", ""),
    )
    return _tidy(body)


def residence_label(data: dict[str, Any]) -> str:
    country = data.get("country", "")
    if country == "US" and data.get("region") in US_STATES:
        return f"{US_STATES[data['region']]}, United States"
    return COUNTRIES.get(country, "Not set")


def _date(value: datetime) -> str:
    return f"{value.day} {value.strftime('%B %Y')}"


def _tidy(text: str) -> str:
    lines = [line.rstrip() for line in text.strip().splitlines()]
    out: list[str] = []
    for line in lines:
        if line == "" and out and out[-1] == "":
            continue
        out.append(line)
    return "\n".join(out) + "\n"
