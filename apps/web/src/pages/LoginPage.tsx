import { useMutation } from "@tanstack/react-query";
import { useState, type SyntheticEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router";

import { identityApi } from "../api/identity";
import { useAuth } from "../auth/authState";
import { Alert, Button, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";
import { AuthLayout } from "./AuthLayout";

export function LoginPage() {
  const { me, setMe } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "/";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const login = useMutation({
    mutationFn: () => identityApi.login(email, password),
    onSuccess: (data) => {
      setMe(data);
      void navigate(from, { replace: true });
    },
  });

  if (me) return <Navigate to="/" replace />;

  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    login.mutate();
  };

  return (
    <AuthLayout title="Sign in">
      <form onSubmit={submit} className="space-y-4" noValidate>
        {login.isError ? <Alert tone="error">{errorText(login.error)}</Alert> : null}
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
        <TextField
          label="Password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => {
            setPassword(e.target.value);
          }}
        />
        <Button type="submit" busy={login.isPending} className="w-full">
          {login.isPending ? "Signing in…" : "Sign in"}
        </Button>
      </form>
      <div className="mt-6 flex justify-between text-sm">
        <Link to="/forgot-password" className="text-slate-700 underline">
          Forgot password?
        </Link>
        <Link to="/signup" className="text-slate-700 underline">
          Create a company account
        </Link>
      </div>
    </AuthLayout>
  );
}
