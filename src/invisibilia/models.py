"""Database models."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from .crypto import EncryptedJSON, EncryptedText


def utcnow() -> datetime:
    """Naive UTC timestamp (SQLite does not keep time zones)."""
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


class Base(DeclarativeBase):
    pass


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(EncryptedJSON)


class Profile(Base):
    """A person whose data should be removed. All personal fields are encrypted."""

    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    label: Mapped[str] = mapped_column(String(80))
    data: Mapped[dict[str, Any]] = mapped_column(EncryptedJSON)
    is_self: Mapped[bool] = mapped_column(Boolean, default=True)
    authorization_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    requests: Mapped[list[RemovalRequest]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )


class Broker(Base):
    """A data broker and how to reach it."""

    __tablename__ = "brokers"
    __table_args__ = (UniqueConstraint("source", "source_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(40))  # "ca-registry" | "custom"
    source_key: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(200), index=True)
    dba: Mapped[str] = mapped_column(String(400), default="")
    website: Mapped[str] = mapped_column(String(400), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    email_override: Mapped[str] = mapped_column(String(200), default="")
    rights_urls: Mapped[list[str]] = mapped_column(JSON, default=list)
    phone: Mapped[str] = mapped_column(String(60), default="")
    address: Mapped[str] = mapped_column(String(400), default="")
    country: Mapped[str] = mapped_column(String(60), default="")
    flags: Mapped[list[str]] = mapped_column(JSON, default=list)
    stats: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    in_registry: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    @property
    def contact_email(self) -> str:
        return self.email_override or self.email

    @property
    def rights_url(self) -> str:
        return self.rights_urls[0] if self.rights_urls else self.website

    @property
    def display_name(self) -> str:
        if self.dba and self.dba.lower() not in self.name.lower():
            return f"{self.name} ({self.dba})"
        return self.name

    @property
    def domain(self) -> str:
        return self.contact_email.rsplit("@", 1)[-1].lower() if self.contact_email else ""


class RequestStatus:
    DRAFT = "draft"  # written, waiting for the user's approval
    QUEUED = "queued"  # approved, waiting for the sender
    SENT = "sent"  # delivered to the broker, clock running
    ACKNOWLEDGED = "acknowledged"  # broker confirmed receipt
    ACTION_REQUIRED = "action_required"  # broker needs something from the user
    COMPLETED = "completed"  # broker confirmed deletion
    NO_DATA = "no_data"  # broker says it holds nothing
    REJECTED = "rejected"  # broker refused
    BOUNCED = "bounced"  # address did not accept mail
    OVERDUE = "overdue"  # deadline and follow-ups exhausted, no answer
    CANCELLED = "cancelled"

    ALL = (
        DRAFT,
        QUEUED,
        SENT,
        ACKNOWLEDGED,
        ACTION_REQUIRED,
        COMPLETED,
        NO_DATA,
        REJECTED,
        BOUNCED,
        OVERDUE,
        CANCELLED,
    )
    WAITING = (SENT, ACKNOWLEDGED)
    RESOLVED = (COMPLETED, NO_DATA)
    NEEDS_USER = (ACTION_REQUIRED, REJECTED, BOUNCED, OVERDUE)
    OPEN = (DRAFT, QUEUED, SENT, ACKNOWLEDGED, ACTION_REQUIRED, BOUNCED, OVERDUE)

    LABELS = {
        DRAFT: "Awaiting your approval",
        QUEUED: "Queued to send",
        SENT: "Sent, awaiting reply",
        ACKNOWLEDGED: "Acknowledged",
        ACTION_REQUIRED: "Needs your action",
        COMPLETED: "Removal confirmed",
        NO_DATA: "No data held",
        REJECTED: "Refused",
        BOUNCED: "Undeliverable",
        OVERDUE: "No response",
        CANCELLED: "Cancelled",
    }


class RemovalRequest(Base):
    """One deletion request from one profile to one broker (per cycle)."""

    __tablename__ = "requests"
    __table_args__ = (
        UniqueConstraint("profile_id", "broker_id", "cycle"),
        Index("ix_requests_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"))
    broker_id: Mapped[int] = mapped_column(ForeignKey("brokers.id"))
    cycle: Mapped[int] = mapped_column(Integer, default=1)
    ref: Mapped[str] = mapped_column(String(20), unique=True)
    regulation: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default=RequestStatus.DRAFT)
    recipient: Mapped[str] = mapped_column(String(200), default="")
    follow_ups: Mapped[int] = mapped_column(Integer, default=0)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    due_at: Mapped[datetime | None] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    profile: Mapped[Profile] = relationship(back_populates="requests")
    broker: Mapped[Broker] = relationship()
    messages: Mapped[list[Message]] = relationship(
        back_populates="request", cascade="all, delete-orphan", order_by="Message.id"
    )
    events: Mapped[list[Event]] = relationship(
        back_populates="request", cascade="all, delete-orphan", order_by="Event.id"
    )

    @property
    def status_label(self) -> str:
        return RequestStatus.LABELS.get(self.status, self.status)


class MessageState:
    DRAFT = "draft"
    QUEUED = "queued"
    SENDING = "sending"  # claimed by a sender; guards against sending twice
    SENT = "sent"
    FAILED = "failed"
    RECEIVED = "received"


class Message(Base):
    """An email sent to, or received from, a broker. Subject and body are encrypted."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"))
    direction: Mapped[str] = mapped_column(String(3))  # "out" | "in"
    kind: Mapped[str] = mapped_column(String(20))  # initial | follow_up | reply
    state: Mapped[str] = mapped_column(String(12), index=True)
    subject: Mapped[str] = mapped_column(EncryptedText)
    body: Mapped[str] = mapped_column(EncryptedText)
    from_addr: Mapped[str] = mapped_column(String(200), default="")
    to_addr: Mapped[str] = mapped_column(String(200), default="")
    message_id: Mapped[str] = mapped_column(String(300), default="", index=True)
    in_reply_to: Mapped[str] = mapped_column(String(300), default="")
    classification: Mapped[str] = mapped_column(String(30), default="")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime)

    request: Mapped[RemovalRequest] = relationship(back_populates="messages")


class Event(Base):
    """Audit trail: everything that happened to a request."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"))
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    type: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(Text, default="")

    request: Mapped[RemovalRequest] = relationship(back_populates="events")


class GuidedTaskState(Base):
    """Progress on a manual opt-out step for a profile."""

    __tablename__ = "guided_tasks"
    __table_args__ = (UniqueConstraint("profile_id", "key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(12), default="todo")  # todo | done | skipped
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MailboxCursor(Base):
    """How far the inbox has been read."""

    __tablename__ = "mailbox_cursors"

    folder: Mapped[str] = mapped_column(String(200), primary_key=True)
    uidvalidity: Mapped[int] = mapped_column(Integer, default=0)
    last_uid: Mapped[int] = mapped_column(Integer, default=0)
