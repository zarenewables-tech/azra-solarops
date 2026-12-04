import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type SyntheticEvent } from "react";
import { Link } from "react-router";

import { clientsApi, type ClientSummary } from "../api/projects";
import { useAuth } from "../auth/authState";
import {
  Alert,
  Badge,
  Button,
  Card,
  CheckboxField,
  TextAreaField,
  TextField,
} from "../components/ui";
import { errorText } from "../components/ui/errorText";

function NewClientForm({ orgId, onDone }: { orgId: string; onDone: () => void }) {
  const qc = useQueryClient();
  const [company, setCompany] = useState("");
  const [country, setCountry] = useState("");
  const [address, setAddress] = useState("");
  const [taxRef, setTaxRef] = useState("");
  const [contactName, setContactName] = useState("");
  const [contactEmail, setContactEmail] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const create = useMutation({
    mutationFn: () =>
      clientsApi.create(orgId, {
        company_name: company,
        country: country.trim().toUpperCase() || null,
        billing_address: address || null,
        tax_reference: taxRef || null,
        contacts: contactName
          ? [
              {
                name: contactName,
                email: contactEmail || null,
                phone: contactPhone || null,
                is_primary: true,
              },
            ]
          : [],
      }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["clients", orgId] });
      onDone();
    },
  });
  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    create.mutate();
  };
  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      {create.isError ? <Alert tone="error">{errorText(create.error)}</Alert> : null}
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          label="Company name"
          required
          value={company}
          onChange={(e) => {
            setCompany(e.target.value);
          }}
        />
        <TextField
          label="Country (2-letter code)"
          hint="For example IN or US. Optional."
          maxLength={2}
          value={country}
          onChange={(e) => {
            setCountry(e.target.value);
          }}
        />
        <TextAreaField
          label="Billing address"
          value={address}
          onChange={(e) => {
            setAddress(e.target.value);
          }}
        />
        <TextField
          label="Tax reference (GSTIN, EIN …)"
          hint="Stored as text for your records only."
          value={taxRef}
          onChange={(e) => {
            setTaxRef(e.target.value);
          }}
        />
      </div>
      <fieldset className="grid gap-4 sm:grid-cols-3">
        <legend className="mb-2 text-sm font-semibold text-slate-800">Primary contact</legend>
        <TextField
          label="Name"
          value={contactName}
          onChange={(e) => {
            setContactName(e.target.value);
          }}
        />
        <TextField
          label="Email"
          type="email"
          value={contactEmail}
          onChange={(e) => {
            setContactEmail(e.target.value);
          }}
        />
        <TextField
          label="Phone"
          value={contactPhone}
          onChange={(e) => {
            setContactPhone(e.target.value);
          }}
        />
      </fieldset>
      <div className="flex gap-2">
        <Button type="submit" busy={create.isPending} disabled={!company.trim()}>
          Save client
        </Button>
        <Button variant="secondary" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function ClientDetailPanel({
  orgId,
  clientId,
  canManage,
}: {
  orgId: string;
  clientId: string;
  canManage: boolean;
}) {
  const qc = useQueryClient();
  const detail = useQuery({
    queryKey: ["client", orgId, clientId],
    queryFn: () => clientsApi.get(orgId, clientId),
  });
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [primary, setPrimary] = useState(false);
  const refresh = async () => {
    await qc.invalidateQueries({ queryKey: ["client", orgId, clientId] });
    await qc.invalidateQueries({ queryKey: ["clients", orgId] });
  };
  const add = useMutation({
    mutationFn: () =>
      clientsApi.addContact(orgId, clientId, { name, email: email || null, is_primary: primary }),
    onSuccess: async () => {
      setName("");
      setEmail("");
      setPrimary(false);
      await refresh();
    },
  });
  const remove = useMutation({
    mutationFn: (contactId: string) => clientsApi.removeContact(orgId, clientId, contactId),
    onSuccess: refresh,
  });
  const archive = useMutation({
    mutationFn: (status: "active" | "archived") => clientsApi.update(orgId, clientId, { status }),
    onSuccess: refresh,
  });

  if (detail.isPending) return <p className="text-sm text-slate-600">Loading client…</p>;
  if (detail.isError) return <Alert tone="error">{errorText(detail.error)}</Alert>;
  const c = detail.data;
  return (
    <div className="space-y-4 rounded-lg border border-slate-200 p-4">
      <dl className="grid gap-2 text-sm sm:grid-cols-2">
        <div>
          <dt className="text-slate-500">Billing address</dt>
          <dd className="whitespace-pre-line">{c.billing_address ?? "—"}</dd>
        </div>
        <div>
          <dt className="text-slate-500">Tax reference</dt>
          <dd>{c.tax_reference ?? "—"}</dd>
        </div>
      </dl>
      <div>
        <h3 className="text-sm font-semibold">Contacts</h3>
        {c.contacts.length === 0 ? (
          <p className="text-sm text-slate-600">No contacts yet.</p>
        ) : (
          <ul className="mt-2 divide-y divide-slate-100 text-sm">
            {c.contacts.map((contact) => (
              <li key={contact.id} className="flex items-center justify-between py-2">
                <span>
                  <span className="font-medium">{contact.name}</span>
                  {contact.is_primary ? (
                    <span className="ml-2">
                      <Badge>Primary</Badge>
                    </span>
                  ) : null}
                  <span className="ml-2 text-slate-500">
                    {[contact.email, contact.phone].filter(Boolean).join(" · ")}
                  </span>
                </span>
                {canManage ? (
                  <Button
                    variant="secondary"
                    busy={remove.isPending && remove.variables === contact.id}
                    onClick={() => {
                      if (window.confirm(`Remove contact ${contact.name}?`))
                        remove.mutate(contact.id);
                    }}
                  >
                    Remove
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        )}
        {remove.isError ? <Alert tone="error">{errorText(remove.error)}</Alert> : null}
      </div>
      {canManage ? (
        <form
          className="grid items-end gap-3 sm:grid-cols-4"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            add.mutate();
          }}
        >
          <TextField
            label="New contact name"
            value={name}
            onChange={(e) => {
              setName(e.target.value);
            }}
          />
          <TextField
            label="Email"
            type="email"
            value={email}
            onChange={(e) => {
              setEmail(e.target.value);
            }}
          />
          <CheckboxField label="Primary contact" checked={primary} onChange={setPrimary} />
          <Button type="submit" busy={add.isPending} disabled={!name.trim()}>
            Add contact
          </Button>
          {add.isError ? (
            <div className="sm:col-span-4">
              <Alert tone="error">{errorText(add.error)}</Alert>
            </div>
          ) : null}
        </form>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Link
          to={`/projects?client_id=${c.id}`}
          className="text-sm font-medium text-slate-900 underline"
        >
          View {c.project_count} project{c.project_count === 1 ? "" : "s"}
        </Link>
        {canManage ? (
          <Button
            variant="secondary"
            busy={archive.isPending}
            onClick={() => {
              archive.mutate(c.status === "active" ? "archived" : "active");
            }}
          >
            {c.status === "active" ? "Archive client" : "Restore client"}
          </Button>
        ) : null}
      </div>
    </div>
  );
}

function ClientRow({
  client,
  orgId,
  open,
  onToggle,
  canManage,
}: {
  client: ClientSummary;
  orgId: string;
  open: boolean;
  onToggle: () => void;
  canManage: boolean;
}) {
  return (
    <li className="py-3">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        className="flex w-full flex-wrap items-center justify-between gap-2 text-left"
      >
        <span>
          <span className="font-medium">{client.company_name}</span>
          {client.status === "archived" ? (
            <span className="ml-2">
              <Badge tone="warning">Archived</Badge>
            </span>
          ) : null}
          <span className="ml-2 text-sm text-slate-500">
            {client.primary_contact ? client.primary_contact.name : "No primary contact"}
          </span>
        </span>
        <span className="text-sm text-slate-600">
          {client.country ?? ""} · {client.project_count} project
          {client.project_count === 1 ? "" : "s"}
        </span>
      </button>
      {open ? (
        <div className="mt-3">
          <ClientDetailPanel orgId={orgId} clientId={client.id} canManage={canManage} />
        </div>
      ) : null}
    </li>
  );
}

export function ClientsPage() {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const [q, setQ] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const [adding, setAdding] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const clients = useQuery({
    queryKey: ["clients", orgId, q, showArchived],
    queryFn: () => clientsApi.list(orgId, q, showArchived),
    enabled: Boolean(orgId),
  });
  const canManage = can("clients.manage");

  return (
    <>
      <h1 className="text-2xl font-semibold">Clients</h1>
      <Card
        title={adding ? "New client" : undefined}
        actions={
          !adding && canManage ? (
            <Button
              onClick={() => {
                setAdding(true);
              }}
            >
              Add client
            </Button>
          ) : null
        }
      >
        {adding ? (
          <NewClientForm
            orgId={orgId}
            onDone={() => {
              setAdding(false);
            }}
          />
        ) : (
          <div className="flex flex-wrap items-end gap-4">
            <TextField
              label="Search clients"
              type="search"
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
              }}
              className="w-72"
            />
            <CheckboxField
              label="Show archived"
              checked={showArchived}
              onChange={setShowArchived}
            />
          </div>
        )}
      </Card>
      <Card>
        {clients.isPending ? (
          <p className="text-sm text-slate-600">Loading clients…</p>
        ) : clients.isError ? (
          <Alert tone="error">{errorText(clients.error)}</Alert>
        ) : clients.data.length === 0 ? (
          <p className="text-sm text-slate-600">
            {q
              ? "No clients match your search."
              : "No clients yet. Add your first client to start a project."}
          </p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {clients.data.map((client) => (
              <ClientRow
                key={client.id}
                client={client}
                orgId={orgId}
                canManage={canManage}
                open={openId === client.id}
                onToggle={() => {
                  setOpenId(openId === client.id ? null : client.id);
                }}
              />
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
