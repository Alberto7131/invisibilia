"""Account, profiles and settings."""

from __future__ import annotations

import json
import re
import tempfile
import time
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import engine, inbox, registry, settings
from ..crypto import hash_password, verify_password
from ..mailer import SmtpTransport, TransportError
from ..models import (
    Broker,
    Event,
    GuidedTaskState,
    MailboxCursor,
    Message,
    Profile,
    RemovalRequest,
    Setting,
    utcnow,
)
from ..registry import EMAIL_RE
from ..regulations import COUNTRIES, US_STATES
from .common import flash, get_db, redirect, render, require_user, safe_next

public = APIRouter()
router = APIRouter(dependencies=[Depends(require_user)])

MIN_PASSWORD = 10
LOCK_AFTER = 5
LOCK_SECONDS = 300


# -- first run and login -----------------------------------------------------


def _has_password(db: Session) -> bool:
    return bool(settings.get(db, "auth")["password_hash"])


def _password_problem(password: str, confirm: str) -> str:
    if len(password) < MIN_PASSWORD:
        return f"Choose a password of at least {MIN_PASSWORD} characters."
    if password != confirm:
        return "The two passwords do not match."
    return ""


@public.get("/setup")
def setup_form(request: Request, db: Session = Depends(get_db)):
    if _has_password(db):
        return redirect("/")
    return render(request, db, "setup.html", error="")


@public.post("/setup")
def setup(
    request: Request,
    db: Session = Depends(get_db),
    password: str = Form(""),
    confirm: str = Form(""),
):
    if _has_password(db):
        return redirect("/")
    problem = _password_problem(password, confirm)
    if problem:
        return render(request, db, "setup.html", status_code=400, error=problem)
    settings.update(db, "auth", password_hash=hash_password(password))
    db.commit()
    request.session["user"] = "owner"
    return redirect("/")


@public.get("/login")
def login_form(request: Request, db: Session = Depends(get_db), next: str = "/"):
    if not _has_password(db):
        return redirect("/setup")
    if request.session.get("user"):
        return redirect(safe_next(next))
    return render(request, db, "login.html", error="", next=safe_next(next))


@public.post("/login")
def login(
    request: Request,
    db: Session = Depends(get_db),
    password: str = Form(""),
    next: str = Form("/"),
):
    if not _has_password(db):
        return redirect("/setup")
    failures: dict[str, list[float]] = request.app.state.login_failures
    who = request.client.host if request.client else "unknown"
    recent = [t for t in failures.get(who, []) if time.time() - t < LOCK_SECONDS]
    if len(recent) >= LOCK_AFTER:
        return render(
            request,
            db,
            "login.html",
            status_code=429,
            error="Too many wrong passwords. Wait five minutes and try again.",
            next=safe_next(next),
        )
    if not verify_password(password, settings.get(db, "auth")["password_hash"]):
        failures[who] = [*recent, time.time()]
        return render(
            request,
            db,
            "login.html",
            status_code=401,
            error="That password is not right.",
            next=safe_next(next),
        )
    failures.pop(who, None)
    request.session.clear()
    request.session["user"] = "owner"
    return redirect(safe_next(next))


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return redirect("/login")


# -- profiles ----------------------------------------------------------------


def _lines(value: str, limit: int = 12) -> list[str]:
    return [line.strip() for line in value.splitlines() if line.strip()][:limit]


def _profile_from_form(form: Any) -> tuple[dict[str, Any], str, bool, list[str]]:
    def text(key: str, size: int = 200) -> str:
        return str(form.get(key, "")).strip()[:size]

    country = text("country", 2).upper()
    region = text("region", 2).upper() if country == "US" else ""
    emails = [e.lower() for e in _lines(str(form.get("emails", "")))]
    dob = text("date_of_birth", 10)
    is_self = form.get("who", "self") == "self"
    data = {
        "full_name": text("full_name"),
        "other_names": _lines(str(form.get("other_names", ""))),
        "emails": emails,
        "phones": _lines(str(form.get("phones", ""))),
        "address": {
            "line1": text("line1"),
            "line2": text("line2"),
            "city": text("city"),
            "region": region or text("region_text", 80),
            "postal_code": text("postal_code", 20),
            "country": country,
        },
        "previous_addresses": _lines(str(form.get("previous_addresses", "")), 6),
        "date_of_birth": dob,
        "country": country,
        "region": region,
        "disclose": {
            "address": bool(form.get("disclose_address")),
            "other_names": bool(form.get("disclose_other_names")),
            "phones": bool(form.get("disclose_phones")),
            "date_of_birth": bool(form.get("disclose_date_of_birth")),
        },
        "agent_name": "" if is_self else text("agent_name"),
    }
    errors = []
    if not data["full_name"]:
        errors.append("Enter the full name the brokers should look for.")
    if not emails:
        errors.append("Enter at least one email address the brokers may hold.")
    for address in emails:
        if not EMAIL_RE.match(address):
            errors.append(f"“{address}” does not look like an email address.")
    if country not in COUNTRIES:
        errors.append("Choose the country of residence. It decides which law the request cites.")
    if country == "US" and region not in US_STATES:
        errors.append("Choose the US state of residence. It decides which law the request cites.")
    if dob:
        try:
            date.fromisoformat(dob)
        except ValueError:
            errors.append("Enter the date of birth as a valid date, or leave it empty.")
    if not is_self:
        if not data["agent_name"]:
            errors.append("Enter your own name: brokers are told who is acting for this person.")
        if not form.get("authorization"):
            errors.append("Confirm that this person has authorised you to act for them.")
    label = text("label", 80) or data["full_name"].split(" ")[0] or "Profile"
    return data, label, is_self, errors


def _profile_page(
    request: Request,
    db: Session,
    *,
    target: Profile | None,
    data,
    label,
    is_self,
    errors,
    status=200,
):
    return render(
        request,
        db,
        "profile_form.html",
        status_code=status,
        target=target,
        data=data,
        label=label,
        is_self=is_self,
        errors=errors,
        countries=COUNTRIES,
        states=US_STATES,
        mail=settings.get(db, "mail"),
    )


EMPTY_PROFILE: dict[str, Any] = {
    "address": {},
    "disclose": {"address": True, "other_names": True, "phones": False, "date_of_birth": False},
}


@router.get("/profiles")
def profiles(request: Request, db: Session = Depends(get_db)):
    rows = db.scalars(select(Profile).order_by(Profile.archived, Profile.id)).all()
    return render(request, db, "profiles.html", rows=rows)


@router.get("/profiles/new")
def profile_new(request: Request, db: Session = Depends(get_db)):
    first = db.scalars(select(Profile.id).limit(1)).first() is None
    return _profile_page(
        request, db, target=None, data=EMPTY_PROFILE, label="", is_self=first, errors=[]
    )


@router.post("/profiles/new")
async def profile_create(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    data, label, is_self, errors = _profile_from_form(form)
    if errors:
        return _profile_page(
            request,
            db,
            target=None,
            data=data,
            label=label,
            is_self=is_self,
            errors=errors,
            status=400,
        )
    profile = Profile(
        label=label,
        data=data,
        is_self=is_self,
        authorization_confirmed_at=None if is_self else utcnow(),
    )
    db.add(profile)
    db.commit()
    request.session["profile_id"] = profile.id
    flash(request, "Profile saved. Next, choose which brokers to contact.")
    return redirect("/campaign")


@router.get("/profiles/{profile_id}")
def profile_edit(profile_id: int, request: Request, db: Session = Depends(get_db)):
    profile = db.get(Profile, profile_id)
    if profile is None:
        raise HTTPException(404, "That profile does not exist.")
    return _profile_page(
        request,
        db,
        target=profile,
        data=profile.data,
        label=profile.label,
        is_self=profile.is_self,
        errors=[],
    )


@router.post("/profiles/{profile_id}")
async def profile_update(profile_id: int, request: Request, db: Session = Depends(get_db)):
    profile = db.get(Profile, profile_id)
    if profile is None:
        raise HTTPException(404, "That profile does not exist.")
    form = await request.form()
    data, label, is_self, errors = _profile_from_form(form)
    if errors:
        return _profile_page(
            request,
            db,
            target=profile,
            data=data,
            label=label,
            is_self=is_self,
            errors=errors,
            status=400,
        )
    profile.data = data
    profile.label = label
    if not is_self and (profile.is_self or profile.authorization_confirmed_at is None):
        profile.authorization_confirmed_at = utcnow()
    profile.is_self = is_self
    rewritten = engine.refresh_drafts(db, profile)
    db.commit()
    note = (
        f" {rewritten} unsent email{'s were' if rewritten != 1 else ' was'} rewritten."
        if rewritten
        else ""
    )
    flash(request, "Profile saved." + note)
    return redirect("/profiles")


@router.post("/profiles/{profile_id}/archive")
def profile_archive(
    profile_id: int, request: Request, db: Session = Depends(get_db), archived: str = Form("1")
):
    profile = db.get(Profile, profile_id)
    if profile is None:
        raise HTTPException(404, "That profile does not exist.")
    profile.archived = archived == "1"
    db.commit()
    flash(
        request,
        "Paused. Nothing more will be sent for this profile." if profile.archived else "Resumed.",
    )
    return redirect("/profiles")


@router.post("/profiles/{profile_id}/delete")
def profile_delete(
    profile_id: int, request: Request, db: Session = Depends(get_db), confirm: str = Form("")
):
    profile = db.get(Profile, profile_id)
    if profile is None:
        raise HTTPException(404, "That profile does not exist.")
    if confirm.strip() != profile.label:
        flash(request, "Type the profile’s name exactly to delete it.", "bad")
        return redirect(f"/profiles/{profile.id}")
    db.delete(profile)
    db.commit()
    request.session.pop("profile_id", None)
    flash(request, "The profile and all of its requests and emails have been deleted.")
    return redirect("/profiles")


# -- settings ----------------------------------------------------------------


def _settings_page(request: Request, db: Session, status: int = 200, **extra: Any):
    return render(
        request,
        db,
        "settings.html",
        status_code=status,
        mail=settings.get(db, "mail"),
        policy=settings.get(db, "policy"),
        registry=settings.get(db, "registry"),
        **extra,
    )


@router.get("/settings")
def settings_page(request: Request, db: Session = Depends(get_db)):
    return _settings_page(request, db)


def _port(value: str, default: int) -> int:
    return int(value) if value.isdigit() and 0 < int(value) < 65536 else default


@router.post("/settings/mail")
def settings_mail(
    request: Request,
    db: Session = Depends(get_db),
    from_name: str = Form(""),
    from_email: str = Form(""),
    smtp_host: str = Form(""),
    smtp_port: str = Form("587"),
    smtp_security: str = Form("starttls"),
    smtp_username: str = Form(""),
    smtp_password: str = Form(""),
    imap_enabled: str = Form(""),
    imap_host: str = Form(""),
    imap_port: str = Form("993"),
    imap_username: str = Form(""),
    imap_password: str = Form(""),
    imap_folder: str = Form("INBOX"),
    action: str = Form("save"),
):
    current = settings.get(db, "mail")
    from_email = from_email.strip().lower()
    if from_email and not EMAIL_RE.match(from_email):
        flash(request, "The “from” address does not look like an email address.", "bad")
        return redirect("/settings#mail")
    mail = {
        **current,
        "from_name": from_name.strip(),
        "from_email": from_email,
        "smtp_host": smtp_host.strip(),
        "smtp_port": _port(smtp_port, 587),
        "smtp_security": smtp_security
        if smtp_security in ("starttls", "ssl", "none")
        else "starttls",
        "smtp_username": smtp_username.strip(),
        # An empty password field means "keep the one already saved".
        "smtp_password": smtp_password or current["smtp_password"],
        "imap_enabled": bool(imap_enabled),
        "imap_host": imap_host.strip(),
        "imap_port": _port(imap_port, 993),
        "imap_username": imap_username.strip(),
        "imap_password": imap_password or current["imap_password"],
        "imap_folder": imap_folder.strip() or "INBOX",
    }
    settings.put(db, "mail", mail)
    settings.update(
        db,
        "runtime",
        mail_error="",
        mail_failures=0,
        mail_backoff_until="",
        inbox_error="",
        digest_refused_at="",
        digest_error="",
    )
    db.commit()
    if action != "test":
        flash(request, "Mail settings saved.")
        return redirect("/settings#mail")

    if settings.get(db, "demo")["enabled"]:
        flash(request, "Demo mode never connects to a mail server.", "warn")
        return redirect("/settings#mail")
    if settings.smtp_ready(mail):
        try:
            SmtpTransport(mail, timeout=15).check()
            flash(request, "Sending works: logged in to the outgoing mail server.")
        except TransportError as exc:
            flash(request, f"Sending does not work yet. {exc}", "bad")
    else:
        flash(
            request, "Enter a “from” address and an outgoing mail server to test sending.", "warn"
        )
    if mail["imap_enabled"]:
        if settings.imap_ready(mail):
            try:
                count = inbox.check(mail)
                flash(request, f"Reading works: opened {mail['imap_folder']} ({count} messages).")
            except inbox.InboxError as exc:
                flash(request, f"Reading replies does not work yet. {exc}", "bad")
        else:
            flash(request, "Enter the incoming mail server and username to test reading.", "warn")
    return redirect("/settings#mail")


@router.post("/settings/policy")
def settings_policy(
    request: Request,
    db: Session = Depends(get_db),
    approval: str = Form("review"),
    daily_limit: int = Form(40),
    min_interval_seconds: int = Form(60),
    max_follow_ups: int = Form(2),
    follow_up_grace_days: int = Form(14),
    recurrence_enabled: str = Form(""),
    recurrence_days: int = Form(90),
    digest: str = Form("off"),
    dashboard_url: str = Form(""),
):
    dashboard_url = dashboard_url.strip()
    if not dashboard_url.startswith(("http://", "https://")) or len(dashboard_url) > 300:
        dashboard_url = ""
    settings.update(
        db,
        "policy",
        approval="auto" if approval == "auto" else "review",
        daily_limit=min(max(daily_limit, 1), 500),
        min_interval_seconds=min(max(min_interval_seconds, 0), 3600),
        max_follow_ups=min(max(max_follow_ups, 0), 4),
        follow_up_grace_days=min(max(follow_up_grace_days, 3), 90),
        recurrence_enabled=bool(recurrence_enabled),
        recurrence_days=min(max(recurrence_days, 30), 730),
        digest=digest if digest in ("daily", "weekly") else "off",
        dashboard_url=dashboard_url,
    )
    if digest not in ("daily", "weekly"):
        settings.update(db, "runtime", digest_refused_at="", digest_error="")
    db.commit()
    flash(request, "Sending rules saved.")
    return redirect("/settings#rules")


@router.post("/settings/password")
def settings_password(
    request: Request,
    db: Session = Depends(get_db),
    current: str = Form(""),
    password: str = Form(""),
    confirm: str = Form(""),
):
    if not verify_password(current, settings.get(db, "auth")["password_hash"]):
        flash(request, "Your current password is not right.", "bad")
        return redirect("/settings#account")
    problem = _password_problem(password, confirm)
    if problem:
        flash(request, problem, "bad")
        return redirect("/settings#account")
    settings.update(db, "auth", password_hash=hash_password(password))
    db.commit()
    flash(request, "Password changed.")
    return redirect("/settings#account")


@router.post("/settings/registry")
async def settings_registry(
    request: Request, db: Session = Depends(get_db), file: UploadFile | None = None
):
    if file is None or not file.filename:
        flash(request, "Choose the registry CSV file first.", "warn")
        return redirect("/settings#brokers")
    raw = await file.read(20_000_001)
    if len(raw) > 20_000_000:
        flash(request, "That file is too large to be a registry export.", "bad")
        return redirect("/settings#brokers")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "registry.csv"
        path.write_bytes(raw)
        try:
            brokers = registry.parse_ca_registry(path)
        except (ValueError, UnicodeDecodeError) as exc:
            flash(request, f"Could not read that file. {exc}", "bad")
            return redirect("/settings#brokers")
    if len(brokers) < 50:
        flash(
            request, "That file has too few brokers to be a full registry; nothing changed.", "bad"
        )
        return redirect("/settings#brokers")
    today = utcnow().date().isoformat()
    payload = registry.build_payload(brokers, edition=f"imported {today}", retrieved=today)
    result = registry.sync_brokers(db, payload)
    settings.put(
        db,
        "registry",
        {**settings.get(db, "registry"), **payload["source"], "user_imported": True},
    )
    db.commit()
    flash(
        request,
        f"Registry updated: {result['added']} new, {result['updated']} refreshed, "
        f"{result['removed']} no longer listed.",
    )
    return redirect("/settings#brokers")


def export_data(db: Session) -> dict[str, Any]:
    """Everything the instance holds about its profiles, in plain JSON."""
    out: dict[str, Any] = {"exported_at": utcnow().isoformat(), "profiles": []}
    for profile in db.scalars(select(Profile).order_by(Profile.id)):
        requests = []
        for item in sorted(profile.requests, key=lambda r: r.id):
            requests.append(
                {
                    "reference": item.ref,
                    "broker": item.broker.name,
                    "recipient": item.recipient,
                    "law": item.regulation,
                    "round": item.cycle,
                    "status": item.status,
                    "created_at": item.created_at.isoformat(),
                    "sent_at": item.sent_at.isoformat() if item.sent_at else None,
                    "due_at": item.due_at.isoformat() if item.due_at else None,
                    "completed_at": item.completed_at.isoformat() if item.completed_at else None,
                    "reminders": item.follow_ups,
                    "messages": [
                        {
                            "direction": m.direction,
                            "kind": m.kind,
                            "state": m.state,
                            "at": (m.sent_at or m.created_at).isoformat(),
                            "from": m.from_addr,
                            "to": m.to_addr,
                            "subject": m.subject,
                            "body": m.body,
                            "detected": m.classification or None,
                        }
                        for m in item.messages
                    ],
                    "history": [
                        {"at": e.at.isoformat(), "type": e.type, "detail": e.detail}
                        for e in item.events
                    ],
                }
            )
        out["profiles"].append(
            {
                "label": profile.label,
                "details": profile.data,
                "is_self": profile.is_self,
                "paused": profile.archived,
                "requests": requests,
            }
        )
    return out


@router.get("/settings/export")
def settings_export(db: Session = Depends(get_db)):
    body = json.dumps(export_data(db), indent=2, ensure_ascii=False)
    name = f"invisibilia-export-{utcnow():%Y%m%d}.json"
    return Response(
        body,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.post("/settings/erase")
def settings_erase(request: Request, db: Session = Depends(get_db), confirm: str = Form("")):
    if re.sub(r"\s+", " ", confirm.strip().lower()) != "delete everything":
        flash(request, "Type “delete everything” to confirm.", "bad")
        return redirect("/settings#data")
    for model in (Event, Message, RemovalRequest, GuidedTaskState, Profile, MailboxCursor):
        db.execute(delete(model))
    db.execute(delete(Broker).where(Broker.source == "custom"))
    db.execute(delete(Setting).where(Setting.key.in_(("mail", "runtime", "demo", "policy"))))
    db.commit()
    request.session.pop("profile_id", None)
    flash(request, "All profiles, requests, emails and mail settings have been deleted.")
    return redirect("/")
