"""Client and contact records (blueprint 20.1, APP-06)."""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import Any

from sqlalchemy import Boolean, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from azra_api.db.base import Base
from azra_api.db.mixins import OrgOwned, Timestamps, UUIDPrimaryKey
from azra_api.db.types import string_enum


class ClientStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class Client(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "clients"

    company_name: Mapped[str] = mapped_column(String(200))
    # ISO 3166-1 alpha-2 country of the client's registered business (not the project's country).
    country: Mapped[str | None] = mapped_column(String(2))
    billing_address: Mapped[str | None] = mapped_column(Text)
    # Free-text tax reference (GSTIN, EIN, ...). Never validated or used for tax calculation here.
    tax_reference: Mapped[str | None] = mapped_column(String(60))
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[ClientStatus] = mapped_column(
        string_enum(ClientStatus, "client_status"), default=ClientStatus.ACTIVE
    )

    contacts: Mapped[list[ClientContact]] = relationship(
        back_populates="client", order_by="ClientContact.name"
    )


class ClientContact(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "client_contacts"
    __table_args__ = (
        # At most one primary contact per client, enforced by the database.
        Index(
            "uq_client_contacts_one_primary",
            "client_id",
            unique=True,
            postgresql_where=text("is_primary"),
        ),
    )

    client_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clients.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    designation: Mapped[str | None] = mapped_column(String(120))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    notification_preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    client: Mapped[Client] = relationship(back_populates="contacts")
