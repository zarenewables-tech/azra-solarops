import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type SyntheticEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { identityApi } from "../api/identity";
import { useAuth } from "../auth/authState";
import { Alert, Button, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";
import { AuthLayout } from "./AuthLayout";

export function InvitePage() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const { me, setMe, selectOrg } = useAuth();
  const navigate = useNavigate();
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");

  const lookup = useQuery({
    queryKey: ["invitation", token],
    queryFn: () => identityApi.lookupInvitation(token),
    enabled: token.length > 0,
    retry: false,
  });

  const accept = useMutation({
    mutationFn: () =>
      lookup.data?.account_exists
        ? identityApi.acceptInvitation(token)
        : identityApi.acceptInvitation(token, fullName, password),
    onSuccess: (data) => {
      setMe(data);
      const joined = data.memberships.find(
        (m) => m.organization.display_name === lookup.data?.organization_name,
      );
      if (joined) selectOrg(joined.organization.id);
      void navigate("/", { replace: true });
    },
  });

  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    accept.mutate();
  };

  let body;
  if (!token) {
    body = <Alert tone="error">This invitation link is incomplete.</Alert>;
  } else if (lookup.isPending) {
    body = <p className="text-slate-600">Checking invitation…</p>;
  } else if (lookup.isError) {
    body = <Alert tone="error">{errorText(lookup.error)}</Alert>;
  } else {
    const inv = lookup.data;
    const signedInAsOther = me && me.user.email !== inv.email;
    body = (
      <div className="space-y-4">
        <p>
          You are invited to join <strong>{inv.organization_name}</strong> as{" "}
          <strong>{inv.role_label}</strong>.
        </p>
        <p className="text-sm text-slate-600">Invitation for {inv.email}</p>
        {accept.isError ? <Alert tone="error">{errorText(accept.error)}</Alert> : null}
        {inv.account_exists ? (
          me && !signedInAsOther ? (
            <Button
              busy={accept.isPending}
              onClick={() => {
                accept.mutate();
              }}
              className="w-full"
            >
              {accept.isPending ? "Joining…" : `Join ${inv.organization_name}`}
            </Button>
          ) : (
            <Alert tone="info">
              {signedInAsOther
                ? `You are signed in as ${me.user.email}. Sign out, then sign in as ${inv.email} and open this link again.`
                : "You already have an account. "}
              {!signedInAsOther ? (
                <Link to="/login" state={{ from: `/invite?token=${token}` }} className="underline">
                  Sign in to accept
                </Link>
              ) : null}
            </Alert>
          )
        ) : (
          <form onSubmit={submit} className="space-y-4" noValidate>
            <TextField
              label="Your full name"
              autoComplete="name"
              required
              value={fullName}
              onChange={(e) => {
                setFullName(e.target.value);
              }}
            />
            <TextField
              label="Choose a password"
              type="password"
              autoComplete="new-password"
              hint="At least 12 characters."
              required
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
              }}
            />
            <Button type="submit" busy={accept.isPending} className="w-full">
              {accept.isPending ? "Creating account…" : "Create account and join"}
            </Button>
          </form>
        )}
      </div>
    );
  }

  return <AuthLayout title="Accept invitation">{body}</AuthLayout>;
}
