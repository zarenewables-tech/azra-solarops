import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type SyntheticEvent } from "react";

import { identityApi, type Member, type Role } from "../api/identity";
import { useAuth } from "../auth/authState";
import { Alert, Button, Card, SelectField, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";

function MemberRow({
  member,
  orgId,
  roleOptions,
  canManage,
  isSelf,
}: {
  member: Member;
  orgId: string;
  roleOptions: { value: string; label: string }[];
  canManage: boolean;
  isSelf: boolean;
}) {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["members", orgId] });
  const update = useMutation({
    mutationFn: (body: { role?: Role; status?: Member["status"] }) =>
      identityApi.updateMember(orgId, member.membership_id, body),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: () => identityApi.removeMember(orgId, member.membership_id),
    onSuccess: refresh,
  });
  const editable = canManage && !isSelf;
  const error = update.error ?? remove.error;

  return (
    <tr className="align-top">
      <td className="py-3 pr-4">
        <div className="font-medium">
          {member.full_name}
          {isSelf ? " (you)" : ""}
        </div>
        <div className="text-slate-500">{member.email}</div>
        {error ? (
          <div className="mt-1 text-red-700" role="alert">
            {errorText(error)}
          </div>
        ) : null}
      </td>
      <td className="py-3 pr-4">
        {editable ? (
          <SelectField
            label={`Role for ${member.full_name}`}
            value={member.role}
            options={roleOptions}
            disabled={update.isPending}
            onChange={(role) => {
              update.mutate({ role: role as Role });
            }}
          />
        ) : (
          member.role_label
        )}
      </td>
      <td className="py-3 pr-4 capitalize">{member.status}</td>
      <td className="py-3 text-right">
        {editable ? (
          <div className="flex justify-end gap-2">
            <Button
              variant="secondary"
              busy={update.isPending}
              onClick={() => {
                update.mutate({ status: member.status === "active" ? "suspended" : "active" });
              }}
            >
              {member.status === "active" ? "Suspend" : "Reactivate"}
            </Button>
            <Button
              variant="danger"
              busy={remove.isPending}
              onClick={() => {
                if (window.confirm(`Remove ${member.full_name} from this organisation?`)) {
                  remove.mutate();
                }
              }}
            >
              Remove
            </Button>
          </div>
        ) : null}
      </td>
    </tr>
  );
}

function InviteForm({
  orgId,
  roleOptions,
}: {
  orgId: string;
  roleOptions: { value: string; label: string }[];
}) {
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("design_engineer");
  const invite = useMutation({
    mutationFn: () => identityApi.invite(orgId, email, role),
    onSuccess: () => {
      setEmail("");
      void qc.invalidateQueries({ queryKey: ["invitations", orgId] });
    },
  });
  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    invite.mutate();
  };
  return (
    <form onSubmit={submit} className="space-y-3" noValidate>
      {invite.isError ? <Alert tone="error">{errorText(invite.error)}</Alert> : null}
      {invite.isSuccess ? (
        <Alert tone={invite.data.email_sent ? "success" : "warning"}>
          {invite.data.email_sent
            ? `Invitation sent to ${invite.data.email}.`
            : `Invitation created for ${invite.data.email}, but the email could not be sent. Check the email settings.`}
        </Alert>
      ) : null}
      <div className="grid gap-3 sm:grid-cols-[1fr_16rem_auto] sm:items-end">
        <TextField
          label="Email address"
          type="email"
          required
          value={email}
          onChange={(e) => {
            setEmail(e.target.value);
          }}
        />
        <SelectField
          label="Role"
          value={role}
          options={roleOptions}
          onChange={(v) => {
            setRole(v as Role);
          }}
        />
        <Button type="submit" busy={invite.isPending}>
          {invite.isPending ? "Sending…" : "Send invitation"}
        </Button>
      </div>
    </form>
  );
}

function PendingInvitations({ orgId }: { orgId: string }) {
  const qc = useQueryClient();
  const invitations = useQuery({
    queryKey: ["invitations", orgId],
    queryFn: () => identityApi.invitations(orgId),
  });
  const revoke = useMutation({
    mutationFn: (id: string) => identityApi.revokeInvitation(orgId, id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["invitations", orgId] }),
  });

  if (invitations.isPending) return <p className="text-slate-600">Loading invitations…</p>;
  if (invitations.isError) return <Alert tone="error">{errorText(invitations.error)}</Alert>;
  if (invitations.data.length === 0) {
    return <p className="text-sm text-slate-600">No pending invitations.</p>;
  }
  return (
    <ul className="divide-y divide-slate-100 text-sm">
      {revoke.isError ? <Alert tone="error">{errorText(revoke.error)}</Alert> : null}
      {invitations.data.map((inv) => (
        <li key={inv.id} className="flex items-center justify-between py-2">
          <span>
            {inv.email} · {inv.role_label} · expires {new Date(inv.expires_at).toLocaleDateString()}
          </span>
          <Button
            variant="secondary"
            busy={revoke.isPending && revoke.variables === inv.id}
            onClick={() => {
              revoke.mutate(inv.id);
            }}
          >
            Revoke
          </Button>
        </li>
      ))}
    </ul>
  );
}

export function TeamPage() {
  const { me, membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const members = useQuery({
    queryKey: ["members", orgId],
    queryFn: () => identityApi.members(orgId),
    enabled: Boolean(orgId),
  });
  const roles = useQuery({
    queryKey: ["roles", orgId],
    queryFn: () => identityApi.roles(orgId),
    enabled: Boolean(orgId),
  });
  const canManage = can("members.manage");
  const isOwner = membership?.role === "org_owner";
  const roleOptions = (roles.data ?? [])
    .filter((r) => isOwner || r.role !== "org_owner")
    .map((r) => ({ value: r.role, label: r.label }));

  return (
    <>
      <Card title="Team members">
        {members.isPending ? (
          <p className="text-slate-600">Loading members…</p>
        ) : members.isError ? (
          <Alert tone="error">{errorText(members.error)}</Alert>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-slate-500">
                <tr>
                  <th scope="col" className="py-2 pr-4 font-medium">
                    Person
                  </th>
                  <th scope="col" className="py-2 pr-4 font-medium">
                    Role
                  </th>
                  <th scope="col" className="py-2 pr-4 font-medium">
                    Status
                  </th>
                  <th scope="col" className="py-2">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {members.data.map((m) => (
                  <MemberRow
                    key={m.membership_id}
                    member={m}
                    orgId={orgId}
                    roleOptions={
                      m.role === "org_owner" && !isOwner
                        ? [{ value: m.role, label: m.role_label }]
                        : roleOptions
                    }
                    canManage={canManage && (isOwner || m.role !== "org_owner")}
                    isSelf={m.user_id === me?.user.id}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {canManage ? (
        <>
          <Card title="Invite someone">
            <InviteForm orgId={orgId} roleOptions={roleOptions} />
          </Card>
          <Card title="Pending invitations">
            <PendingInvitations orgId={orgId} />
          </Card>
        </>
      ) : null}
    </>
  );
}
