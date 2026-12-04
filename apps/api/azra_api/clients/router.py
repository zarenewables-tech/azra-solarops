"""Client and contact endpoints: /api/v1/organizations/{org_id}/clients.

Every query filters by the caller's organisation; a client id from another organisation is
answered with 404, exactly like a missing one.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from azra_api.audit import service as audit
from azra_api.clients.models import Client, ClientContact, ClientStatus
from azra_api.clients.schemas import (
    ClientIn,
    ClientOut,
    ClientSummary,
    ClientUpdate,
    ContactIn,
    ContactOut,
    ContactUpdate,
)
from azra_api.core.http import client_ip
from azra_api.core.text import escape_like
from azra_api.identity.deps import DbSession, OrgContext, require_permission
from azra_api.identity.roles import Permission
from azra_api.projects.models import Project

router = APIRouter(prefix="/organizations/{org_id}/clients", tags=["clients"])

CanReadClients = Annotated[OrgContext, Depends(require_permission(Permission.CLIENTS_READ))]
CanManageClients = Annotated[OrgContext, Depends(require_permission(Permission.CLIENTS_MANAGE))]


def get_client_or_404(
    db: Session, org_id: uuid.UUID, client_id: uuid.UUID, *, lock: bool = False
) -> Client:
    stmt = select(Client).where(Client.id == client_id, Client.organization_id == org_id)
    if lock:
        # Serialises contact changes per client so "one primary contact" holds under concurrency.
        stmt = stmt.with_for_update()
    client = db.scalar(stmt)
    if client is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client not found.")
    return client


def _contact_or_404(db: Session, client: Client, contact_id: uuid.UUID) -> ClientContact:
    contact = db.scalar(
        select(ClientContact).where(
            ClientContact.id == contact_id,
            ClientContact.client_id == client.id,
            ClientContact.organization_id == client.organization_id,
        )
    )
    if contact is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contact not found.")
    return contact


def _project_count(db: Session, client: Client) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(Project)
            .where(
                Project.client_id == client.id, Project.organization_id == client.organization_id
            )
        )
        or 0
    )


def _clear_primary(db: Session, client: Client, keep: uuid.UUID | None) -> None:
    stmt = (
        update(ClientContact)
        .where(ClientContact.client_id == client.id, ClientContact.is_primary.is_(True))
        .values(is_primary=False)
    )
    if keep is not None:
        stmt = stmt.where(ClientContact.id != keep)
    db.execute(stmt)


def _client_out(db: Session, client: Client) -> ClientOut:
    db.refresh(client, ["contacts"])
    return ClientOut(
        id=client.id,
        company_name=client.company_name,
        country=client.country,
        billing_address=client.billing_address,
        tax_reference=client.tax_reference,
        notes=client.notes,
        status=client.status,
        contacts=[ContactOut.model_validate(c) for c in client.contacts],
        project_count=_project_count(db, client),
        created_at=client.created_at,
        updated_at=client.updated_at,
    )


def _new_contact(client: Client, body: ContactIn, actor_id: uuid.UUID) -> ClientContact:
    return ClientContact(
        organization_id=client.organization_id,
        client_id=client.id,
        created_by=actor_id,
        name=body.name,
        email=str(body.email).lower() if body.email else None,
        phone=body.phone,
        designation=body.designation,
        is_primary=body.is_primary,
        notification_preferences=body.notification_preferences.model_dump(),
    )


@router.get("", response_model=list[ClientSummary])
def list_clients(
    ctx: CanReadClients,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=100)] = None,
    include_archived: bool = False,
) -> list[ClientSummary]:
    stmt = select(Client).where(Client.organization_id == ctx.organization.id)
    if not include_archived:
        stmt = stmt.where(Client.status == ClientStatus.ACTIVE)
    if q:
        stmt = stmt.where(Client.company_name.ilike(f"%{escape_like(q)}%", escape="\\"))
    clients = db.scalars(stmt.order_by(Client.company_name).limit(500)).all()
    ids = [c.id for c in clients]
    counts: dict[uuid.UUID, int] = {}
    primaries: dict[uuid.UUID, ClientContact] = {}
    if ids:
        counts = {
            cid: int(n)
            for cid, n in db.execute(
                select(Project.client_id, func.count())
                .where(Project.organization_id == ctx.organization.id, Project.client_id.in_(ids))
                .group_by(Project.client_id)
            ).all()
            if cid is not None
        }
        for contact in db.scalars(
            select(ClientContact).where(
                ClientContact.client_id.in_(ids), ClientContact.is_primary.is_(True)
            )
        ):
            primaries[contact.client_id] = contact
    return [
        ClientSummary(
            id=c.id,
            company_name=c.company_name,
            country=c.country,
            status=c.status,
            primary_contact=ContactOut.model_validate(primaries[c.id])
            if c.id in primaries
            else None,
            project_count=counts.get(c.id, 0),
            created_at=c.created_at,
        )
        for c in clients
    ]


@router.post("", response_model=ClientOut, status_code=status.HTTP_201_CREATED)
def create_client(
    body: ClientIn, request: Request, ctx: CanManageClients, db: DbSession
) -> ClientOut:
    if sum(1 for c in body.contacts if c.is_primary) > 1:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Only one contact can be primary."
        )
    client = Client(
        organization_id=ctx.organization.id,
        created_by=ctx.user.id,
        company_name=body.company_name,
        country=body.country,
        billing_address=body.billing_address,
        tax_reference=body.tax_reference,
        notes=body.notes,
    )
    db.add(client)
    db.flush()
    for contact in body.contacts:
        db.add(_new_contact(client, contact, ctx.user.id))
    audit.record(
        db,
        "client.created",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        target_type="client",
        target_id=client.id,
        details={"company_name": client.company_name},
        ip_address=client_ip(request),
    )
    db.commit()
    return _client_out(db, client)


@router.get("/{client_id}", response_model=ClientOut)
def get_client(client_id: uuid.UUID, ctx: CanReadClients, db: DbSession) -> ClientOut:
    return _client_out(db, get_client_or_404(db, ctx.organization.id, client_id))


@router.patch("/{client_id}", response_model=ClientOut)
def update_client(
    client_id: uuid.UUID,
    body: ClientUpdate,
    request: Request,
    ctx: CanManageClients,
    db: DbSession,
) -> ClientOut:
    client = get_client_or_404(db, ctx.organization.id, client_id)
    changes: dict[str, Any] = body.model_dump(exclude_unset=True)
    if changes.get("company_name") is None:
        changes.pop("company_name", None)
    if changes.get("status") is None:
        changes.pop("status", None)
    for key, value in changes.items():
        setattr(client, key, value)
    if changes:
        audit.record(
            db,
            "client.updated",
            actor_user_id=ctx.user.id,
            organization_id=ctx.organization.id,
            target_type="client",
            target_id=client.id,
            details={"fields": sorted(changes)},
            ip_address=client_ip(request),
        )
    db.commit()
    return _client_out(db, client)


@router.post(
    "/{client_id}/contacts", response_model=ContactOut, status_code=status.HTTP_201_CREATED
)
def add_contact(
    client_id: uuid.UUID,
    body: ContactIn,
    request: Request,
    ctx: CanManageClients,
    db: DbSession,
) -> ContactOut:
    client = get_client_or_404(db, ctx.organization.id, client_id, lock=True)
    if body.is_primary:
        _clear_primary(db, client, keep=None)
    contact = _new_contact(client, body, ctx.user.id)
    db.add(contact)
    db.flush()
    audit.record(
        db,
        "client.contact_added",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        target_type="client",
        target_id=client.id,
        details={"contact_id": str(contact.id)},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(contact)
    return ContactOut.model_validate(contact)


@router.patch("/{client_id}/contacts/{contact_id}", response_model=ContactOut)
def update_contact(
    client_id: uuid.UUID,
    contact_id: uuid.UUID,
    body: ContactUpdate,
    request: Request,
    ctx: CanManageClients,
    db: DbSession,
) -> ContactOut:
    client = get_client_or_404(db, ctx.organization.id, client_id, lock=True)
    contact = _contact_or_404(db, client, contact_id)
    changes = body.model_dump(exclude_unset=True)
    for required in ("name", "is_primary", "notification_preferences"):
        if changes.get(required) is None:
            changes.pop(required, None)
    if changes.get("email"):
        changes["email"] = str(changes["email"]).lower()
    if changes.get("is_primary"):
        _clear_primary(db, client, keep=contact.id)
    for key, value in changes.items():
        setattr(contact, key, value)
    if changes:
        audit.record(
            db,
            "client.contact_updated",
            actor_user_id=ctx.user.id,
            organization_id=ctx.organization.id,
            target_type="client",
            target_id=client.id,
            details={"contact_id": str(contact.id), "fields": sorted(changes)},
            ip_address=client_ip(request),
        )
    db.commit()
    db.refresh(contact)
    return ContactOut.model_validate(contact)


@router.delete("/{client_id}/contacts/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(
    client_id: uuid.UUID,
    contact_id: uuid.UUID,
    request: Request,
    ctx: CanManageClients,
    db: DbSession,
) -> Response:
    client = get_client_or_404(db, ctx.organization.id, client_id)
    contact = _contact_or_404(db, client, contact_id)
    db.delete(contact)
    audit.record(
        db,
        "client.contact_removed",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        target_type="client",
        target_id=client.id,
        details={"contact_id": str(contact_id)},
        ip_address=client_ip(request),
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
