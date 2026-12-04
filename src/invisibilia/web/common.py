"""Shared plumbing for the web UI: database access, login, CSRF, rendering."""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import __version__, classifier, settings
from ..composer import residence_label
from ..models import Message, MessageState, Profile, RemovalRequest, RequestStatus, utcnow
from ..registry import FLAG_LABELS, SENSITIVE_FLAGS

HERE = Path(__file__).parent
templates = Jinja2Templates(directory=str(HERE / "templates"))


class Redirect(Exception):
    def __init__(self, url: str):
        self.url = url


def get_db(request: Request) -> Iterator[Session]:
    session: Session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def require_user(request: Request, db: Session = Depends(get_db)) -> None:
    if not settings.get(db, "auth")["password_hash"]:
        raise Redirect("/setup")
    if not request.session.get("user"):
        target = request.url.path
        if request.url.query:
            target += "?" + request.url.query
        raise Redirect("/login" + ("?" + urlencode({"next": target}) if target != "/" else ""))


def csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return token


async def csrf_protect(request: Request) -> None:
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return
    form = await request.form()
    sent = form.get("csrf")
    expected = request.session.get("csrf")
    if not expected or not isinstance(sent, str) or not hmac.compare_digest(sent, expected):
        raise HTTPException(403, "This form has expired. Go back, reload the page and try again.")


def flash(request: Request, text: str, kind: str = "ok") -> None:
    request.session.setdefault("flash", []).append({"text": text, "kind": kind})


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def safe_next(target: str | None) -> str:
    """Only allow redirects back into this app."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return "/"


def active_profile(request: Request, db: Session) -> Profile | None:
    chosen = request.query_params.get("p") or request.session.get("profile_id")
    profile = None
    if chosen and str(chosen).isdigit():
        profile = db.get(Profile, int(chosen))
        if profile is not None and profile.archived:
            profile = None
    if profile is None:
        profile = db.scalars(
            select(Profile).where(Profile.archived.is_(False)).order_by(Profile.id)
        ).first()
    if profile is not None:
        request.session["profile_id"] = profile.id
    return profile


def nav_counts(db: Session, profile: Profile | None) -> dict[str, int]:
    if profile is None:
        return {"outbox": 0, "attention": 0}
    outbox = db.scalar(
        select(func.count(Message.id))
        .join(RemovalRequest)
        .where(
            RemovalRequest.profile_id == profile.id,
            Message.direction == "out",
            Message.state.in_((MessageState.DRAFT, MessageState.FAILED)),
        )
    )
    attention = db.scalar(
        select(func.count(RemovalRequest.id)).where(
            RemovalRequest.profile_id == profile.id,
            RemovalRequest.status.in_(RequestStatus.NEEDS_USER)
            | (
                RemovalRequest.needs_review.is_(True)
                & (RemovalRequest.status != RequestStatus.CANCELLED)
            ),
        )
    )
    return {"outbox": outbox or 0, "attention": attention or 0}


def render(request: Request, db: Session, name: str, status_code: int = 200, **context: Any):
    profile = context.pop("profile", None) or active_profile(request, db)
    mail = settings.get(db, "mail")
    base = {
        "csrf": csrf_token(request),
        "flashes": request.session.pop("flash", []),
        "profiles": db.scalars(
            select(Profile).where(Profile.archived.is_(False)).order_by(Profile.id)
        ).all(),
        "active": profile,
        "counts": nav_counts(db, profile),
        "demo": settings.get(db, "demo")["enabled"],
        "smtp_ready": settings.smtp_ready(mail),
        "runtime": settings.get(db, "runtime"),
        "version": __version__,
        "path": request.url.path,
        "S": RequestStatus,
        "now": utcnow(),
        "logged_in": bool(request.session.get("user")),
    }
    base.update(context)
    return templates.TemplateResponse(request, name, base, status_code=status_code)


# -- template helpers --------------------------------------------------------


def fmt_date(value: datetime | None) -> str:
    return f"{value.day} {value.strftime('%b %Y')}" if value else "-"


def fmt_datetime(value: datetime | None) -> str:
    return f"{value.day} {value.strftime('%b %Y, %H:%M')} UTC" if value else "-"


def rel_time(value: datetime | None, now: datetime | None = None) -> str:
    if value is None:
        return "-"
    now = now or utcnow()
    seconds = (now - value).total_seconds()
    future = seconds < 0
    seconds = abs(seconds)
    if seconds < 90:
        text = "a minute"
    elif seconds < 3600:
        text = f"{round(seconds / 60)} minutes"
    elif seconds < 86400 * 1.5:
        hours = round(seconds / 3600)
        text = f"{hours} hour{'s' if hours != 1 else ''}"
    else:
        days = round(seconds / 86400)
        text = f"{days} days"
    return f"in {text}" if future else f"{text} ago"


def days_left(value: datetime | None, now: datetime | None = None) -> int | None:
    if value is None:
        return None
    return ((value - (now or utcnow())).days) if value else None


def mailto(message: Message) -> str:
    return (
        f"mailto:{quote(message.to_addr)}?subject={quote(message.subject)}"
        f"&body={quote(message.body)}"
    )


def qs(request: Request, **changes: Any) -> str:
    """Current query string with some parameters replaced (None removes one)."""
    params = dict(request.query_params)
    for key, value in changes.items():
        if value is None or value == "":
            params.pop(key, None)
        else:
            params[key] = str(value)
    return "?" + urlencode(params) if params else "?"


STATUS_TONE = {
    RequestStatus.DRAFT: "muted",
    RequestStatus.QUEUED: "muted",
    RequestStatus.SENT: "info",
    RequestStatus.ACKNOWLEDGED: "info",
    RequestStatus.ACTION_REQUIRED: "warn",
    RequestStatus.COMPLETED: "good",
    RequestStatus.NO_DATA: "good",
    RequestStatus.REJECTED: "bad",
    RequestStatus.BOUNCED: "bad",
    RequestStatus.OVERDUE: "warn",
    RequestStatus.CANCELLED: "muted",
}

templates.env.filters.update(
    date=fmt_date,
    datetime=fmt_datetime,
    rel=rel_time,
    todt=lambda text: datetime.fromisoformat(text) if text else None,
    flag=lambda f: FLAG_LABELS.get(f, f),
)
templates.env.globals.update(
    status_label=lambda s: RequestStatus.LABELS.get(s, s),
    status_tone=lambda s: STATUS_TONE.get(s, "muted"),
    reply_label=lambda c: classifier.LABELS.get(c, c),
    residence_label=residence_label,
    days_left=days_left,
    mailto=mailto,
    qs=qs,
    FLAG_LABELS=FLAG_LABELS,
    SENSITIVE_FLAGS=SENSITIVE_FLAGS,
)
