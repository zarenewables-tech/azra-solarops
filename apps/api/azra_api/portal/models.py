"""Client reviews and comments (blueprint 20: comments; ADR 0013).

A client review shares one internally approved document package with the project's client.
The client's decision (accept, or request changes) is a record of the client's review. It is not
a permit, utility, DISCOM or authority approval, and it does not replace engineering sign-off.
Decided and withdrawn reviews are locked, and comment text never changes once written
(database triggers).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from azra_api.db.base import Base
from azra_api.db.mixins import OrgOwned, Timestamps, UUIDPrimaryKey
from azra_api.db.types import string_enum


class ClientReviewStatus(StrEnum):
    OPEN = "open"  # waiting for the client's decision
    ACCEPTED = "accepted"  # the client accepted the shared documents
    CHANGES_REQUESTED = "changes_requested"  # the client asked for a revision
    WITHDRAWN = "withdrawn"  # the organisation took the share back


class ClientDecision(StrEnum):
    ACCEPTED = "accepted"
    CHANGES_REQUESTED = "changes_requested"


class ClientReview(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """One package shared with the client. ``created_by`` is the person who shared it."""

    __tablename__ = "client_reviews"
    __table_args__ = (
        UniqueConstraint("project_id", "review_number", name="uq_client_review_number"),
        # One review waiting for the client per project at a time.
        Index(
            "uq_client_reviews_one_open",
            "project_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    client_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clients.id", ondelete="RESTRICT"), index=True
    )
    design_revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("design_revisions.id", ondelete="RESTRICT")
    )
    document_package_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_packages.id", ondelete="RESTRICT")
    )
    # The internal QA review whose approval sign-off covers the shared package.
    qa_review_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("qa_reviews.id", ondelete="RESTRICT")
    )
    review_number: Mapped[int] = mapped_column(Integer)
    revision_code: Mapped[str] = mapped_column(String(20))
    package_number: Mapped[int] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(String(2000), default="")
    status: Mapped[ClientReviewStatus] = mapped_column(
        string_enum(ClientReviewStatus, "client_review_status"), default=ClientReviewStatus.OPEN
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    decided_by_name: Mapped[str | None] = mapped_column(String(200))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_comment: Mapped[str | None] = mapped_column(String(4000))
    # The exact statement the client confirmed with the decision.
    decision_statement: Mapped[str | None] = mapped_column(Text)
    withdrawn_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdraw_reason: Mapped[str | None] = mapped_column(String(2000))


class CommentVisibility(StrEnum):
    CLIENT = "client"  # seen by the client and the organisation
    INTERNAL = "internal"  # seen by the organisation only


class CommentStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"


class AuthorSide(StrEnum):
    CLIENT = "client"
    INTERNAL = "internal"


class Comment(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """A comment on a shared package or one of its documents (blueprint 20 `comments`).
    ``created_by`` is the author."""

    __tablename__ = "comments"
    __table_args__ = (Index("ix_comments_project_created", "project_id", "created_at"),)

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT")
    )
    design_revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("design_revisions.id", ondelete="RESTRICT")
    )
    client_review_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("client_reviews.id", ondelete="RESTRICT"), index=True
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("generated_documents.id", ondelete="RESTRICT")
    )
    reply_to_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("comments.id", ondelete="RESTRICT")
    )
    author_side: Mapped[AuthorSide] = mapped_column(string_enum(AuthorSide, "comment_author_side"))
    comment_text: Mapped[str] = mapped_column(String(4000))
    # Where on the document the comment applies, as the author described it, e.g.
    # {"location": "Sheet 2, inverter schedule"}.
    anchor_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    visibility: Mapped[CommentVisibility] = mapped_column(
        string_enum(CommentVisibility, "comment_visibility")
    )
    status: Mapped[CommentStatus] = mapped_column(
        string_enum(CommentStatus, "comment_status"), default=CommentStatus.OPEN
    )
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
