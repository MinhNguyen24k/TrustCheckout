"""Email delivery log — one row per attempted outgoing email.

The log records *that* a mail was attempted, to whom, for which
template, and whether it was sent or failed (with the error). It
never stores the email body: the verification token inside it is a
credential until used, and bodies belong in the mail provider's
sent folder, not in our database.
"""

from __future__ import annotations

import enum
import uuid

from sqlalchemy import Enum, Index, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class EmailLogStatus(enum.StrEnum):
    SENT = "sent"
    FAILED = "failed"


class EmailLog(Base):
    """One attempted email. ``organization_id`` is null for account
    mail (registration / verification) that has no organization yet.
    """

    __tablename__ = "email_log"
    __table_args__ = (
        Index("ix_email_log_recipient", "recipient"),
        Index("ix_email_log_status", "status"),
    )

    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    recipient: Mapped[str] = mapped_column(String(320), nullable=False)
    template: Mapped[str] = mapped_column(String(60), nullable=False)
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[EmailLogStatus] = mapped_column(
        Enum(
            EmailLogStatus,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    # Short failure reason (SMTP error text, truncated). Never a
    # secret: smtplib errors do not contain credentials.
    error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
