"""API schemas for client reviews and the client portal (ADR 0013)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from azra_api.design.models import RevisionStatus
from azra_api.portal.models import (
    AuthorSide,
    ClientDecision,
    ClientReviewStatus,
    CommentStatus,
    CommentVisibility,
)
from azra_api.projects.models import CountryCode, ProjectStatus
from azra_api.projects.schemas import PersonRef
from document_engine.model import DocumentType


class ShareIn(BaseModel):
    design_revision_id: uuid.UUID
    message: str = Field(default="", max_length=2000)


class WithdrawIn(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class CommentIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    document_id: uuid.UUID | None = None
    location: str = Field(default="", max_length=300)
    reply_to_id: uuid.UUID | None = None


class InternalCommentIn(CommentIn):
    visibility: CommentVisibility = CommentVisibility.CLIENT


class DecisionIn(BaseModel):
    decision: ClientDecision
    comment: str = Field(default="", max_length=4000)
    # The client must confirm the statement shown with the decision.
    confirm_statement: bool


class CommentOut(BaseModel):
    id: uuid.UUID
    client_review_id: uuid.UUID
    document_id: uuid.UUID | None
    reply_to_id: uuid.UUID | None
    author: PersonRef | None
    author_side: AuthorSide
    text: str
    location: str
    visibility: CommentVisibility
    status: CommentStatus
    resolved_by: PersonRef | None
    resolved_at: datetime | None
    created_at: datetime


class SharedDocumentOut(BaseModel):
    id: uuid.UUID
    document_type: DocumentType
    title: str
    document_number: str
    revision_code: str
    file_id: uuid.UUID
    csv_file_id: uuid.UUID | None
    dxf_file_id: uuid.UUID | None
    svg_file_id: uuid.UUID | None
    sha256: str


class ClientReviewOut(BaseModel):
    id: uuid.UUID
    review_number: int
    design_revision_id: uuid.UUID
    revision_code: str
    revision_status: RevisionStatus
    package_id: uuid.UUID
    package_number: int
    message: str
    status: ClientReviewStatus
    shared_by: PersonRef | None
    shared_at: datetime
    decided_by_name: str | None
    decided_at: datetime | None
    decision_comment: str | None
    decision_statement: str | None
    withdrawn_by: PersonRef | None
    withdrawn_at: datetime | None
    withdraw_reason: str | None
    documents: list[SharedDocumentOut]
    comments: list[CommentOut]
    open_comment_count: int


class ClientRef(BaseModel):
    id: uuid.UUID
    company_name: str


class RevisionRef(BaseModel):
    id: uuid.UUID
    revision_code: str


class ProjectClientReviewsOut(BaseModel):
    """The organisation's view of one project's client reviews."""

    client: ClientRef | None
    client_user_count: int
    share_blockers: list[str]
    shareable_revisions: list[RevisionRef]
    reviews: list[ClientReviewOut]
    notice: str


class PortalProjectSummary(BaseModel):
    id: uuid.UUID
    project_number: str
    name: str
    country_code: CountryCode
    location: str
    status: ProjectStatus
    awaiting_decision: bool
    latest_shared_at: datetime


class IssuedPackageOut(BaseModel):
    """The final documents of a revision the client reviewed, issued by the approving
    engineer. Not a permit, interconnection or authority approval."""

    id: uuid.UUID
    package_number: int
    revision_code: str
    purpose: str
    issued_at: datetime
    documents: list[SharedDocumentOut]


class PortalProjectOut(PortalProjectSummary):
    client: ClientRef
    reviews: list[ClientReviewOut]
    issued_packages: list[IssuedPackageOut]
    decision_statements: dict[str, str]
    notice: str
