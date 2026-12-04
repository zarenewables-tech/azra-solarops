import { useMutation } from "@tanstack/react-query";
import { useState, type SyntheticEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router";

import { identityApi } from "../api/identity";
import { useAuth } from "../auth/authState";
import { Alert, Button, SelectField, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";
import { AuthLayout } from "./AuthLayout";

function browserTimeZone(country: "IN" | "US"): string {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  if (tz) return tz;
  return country === "IN" ? "Asia/Kolkata" : "America/New_York";
}

export function SignupPage() {
  const { me, setMe } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({
    full_name: "",
    email: "",
    password: "",
    organization_name: "",
    country_code: "IN" as "IN" | "US",
    accept_terms: false,
  });
  const set = (key: keyof typeof form) => (value: string | boolean) => {
    setForm((f) => ({ ...f, [key]: value }));
  };

  const signup = useMutation({
    mutationFn: () => identityApi.signup({ ...form, timezone: browserTimeZone(form.country_code) }),
    onSuccess: (data) => {
      setMe(data);
      void navigate("/", { replace: true });
    },
  });

  if (me) return <Navigate to="/" replace />;

  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    signup.mutate();
  };

  return (
    <AuthLayout title="Create your company account">
      <form onSubmit={submit} className="space-y-4" noValidate>
        {signup.isError ? <Alert tone="error">{errorText(signup.error)}</Alert> : null}
        <TextField
          label="Your full name"
          autoComplete="name"
          required
          value={form.full_name}
          onChange={(e) => {
            set("full_name")(e.target.value);
          }}
        />
        <TextField
          label="Work email"
          type="email"
          autoComplete="email"
          required
          value={form.email}
          onChange={(e) => {
            set("email")(e.target.value);
          }}
        />
        <TextField
          label="Password"
          type="password"
          autoComplete="new-password"
          required
          hint="At least 12 characters."
          value={form.password}
          onChange={(e) => {
            set("password")(e.target.value);
          }}
        />
        <TextField
          label="Company name"
          autoComplete="organization"
          required
          value={form.organization_name}
          onChange={(e) => {
            set("organization_name")(e.target.value);
          }}
        />
        <SelectField
          label="Company registered in"
          value={form.country_code}
          onChange={set("country_code")}
          options={[
            { value: "IN", label: "India" },
            { value: "US", label: "United States" },
          ]}
        />
        <p className="text-xs text-slate-500">
          This sets your company defaults only. Each project chooses its own country and rules.
        </p>
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-1"
            checked={form.accept_terms}
            onChange={(e) => {
              set("accept_terms")(e.target.checked);
            }}
          />
          <span>I accept the terms of service and privacy notice on behalf of my company.</span>
        </label>
        <Button type="submit" busy={signup.isPending} className="w-full">
          {signup.isPending ? "Creating account…" : "Create account"}
        </Button>
      </form>
      <p className="mt-6 text-sm">
        Already have an account?{" "}
        <Link to="/login" className="underline">
          Sign in
        </Link>
      </p>
    </AuthLayout>
  );
}
