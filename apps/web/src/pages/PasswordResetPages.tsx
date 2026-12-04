import { useMutation } from "@tanstack/react-query";
import { useState, type SyntheticEvent } from "react";
import { Link, useSearchParams } from "react-router";

import { identityApi } from "../api/identity";
import { Alert, Button, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";
import { AuthLayout } from "./AuthLayout";

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const request = useMutation({ mutationFn: () => identityApi.requestPasswordReset(email) });

  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    request.mutate();
  };

  return (
    <AuthLayout title="Reset your password">
      {request.isSuccess ? (
        <Alert tone="success">{request.data.detail}</Alert>
      ) : (
        <form onSubmit={submit} className="space-y-4" noValidate>
          {request.isError ? <Alert tone="error">{errorText(request.error)}</Alert> : null}
          <TextField
            label="Email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => {
              setEmail(e.target.value);
            }}
          />
          <Button type="submit" busy={request.isPending} className="w-full">
            {request.isPending ? "Sending…" : "Send reset link"}
          </Button>
        </form>
      )}
      <p className="mt-6 text-sm">
        <Link to="/login" className="underline">
          Back to sign in
        </Link>
      </p>
    </AuthLayout>
  );
}

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const [password, setPassword] = useState("");
  const confirm = useMutation({
    mutationFn: () => identityApi.confirmPasswordReset(token, password),
  });

  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    confirm.mutate();
  };

  if (!token) {
    return (
      <AuthLayout title="Choose a new password">
        <Alert tone="error">This link is missing its reset code. Request a new link.</Alert>
        <p className="mt-6 text-sm">
          <Link to="/forgot-password" className="underline">
            Request a new link
          </Link>
        </p>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Choose a new password">
      {confirm.isSuccess ? (
        <>
          <Alert tone="success">Your password has been changed. Sign in with it now.</Alert>
          <p className="mt-6 text-sm">
            <Link to="/login" className="underline">
              Go to sign in
            </Link>
          </p>
        </>
      ) : (
        <form onSubmit={submit} className="space-y-4" noValidate>
          {confirm.isError ? <Alert tone="error">{errorText(confirm.error)}</Alert> : null}
          <TextField
            label="New password"
            type="password"
            autoComplete="new-password"
            hint="At least 12 characters. You will be signed out on all devices."
            required
            value={password}
            onChange={(e) => {
              setPassword(e.target.value);
            }}
          />
          <Button type="submit" busy={confirm.isPending} className="w-full">
            {confirm.isPending ? "Saving…" : "Save new password"}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
