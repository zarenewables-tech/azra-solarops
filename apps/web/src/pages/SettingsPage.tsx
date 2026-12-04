import { useMutation } from "@tanstack/react-query";
import { useState, type SyntheticEvent } from "react";

import { identityApi, type Organization } from "../api/identity";
import { useAuth } from "../auth/authState";
import { Alert, Button, Card, SelectField, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";

function SettingsForm({ org }: { org: Organization }) {
  const { me, setMe } = useAuth();
  const [form, setForm] = useState({
    legal_name: org.legal_name,
    display_name: org.display_name,
    default_currency: org.default_currency,
    timezone: org.timezone,
    default_unit_system: org.default_unit_system,
  });
  const save = useMutation({
    mutationFn: () => identityApi.updateOrganization(org.id, form),
    onSuccess: (updated) => {
      if (me) {
        setMe({
          ...me,
          memberships: me.memberships.map((m) =>
            m.organization.id === updated.id ? { ...m, organization: updated } : m,
          ),
        });
      }
    },
  });
  const field = (key: keyof typeof form) => (e: { target: { value: string } }) => {
    setForm((f) => ({ ...f, [key]: e.target.value }));
  };
  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    save.mutate();
  };

  return (
    <form onSubmit={submit} className="grid max-w-2xl gap-4" noValidate>
      {save.isError ? <Alert tone="error">{errorText(save.error)}</Alert> : null}
      {save.isSuccess ? <Alert tone="success">Settings saved.</Alert> : null}
      <TextField label="Legal name" value={form.legal_name} onChange={field("legal_name")} />
      <TextField label="Display name" value={form.display_name} onChange={field("display_name")} />
      <TextField
        label="Default currency"
        hint="Three-letter code, for example INR or USD."
        value={form.default_currency}
        onChange={field("default_currency")}
      />
      <TextField
        label="Time zone"
        hint="IANA name, for example Asia/Kolkata or America/Chicago."
        value={form.timezone}
        onChange={field("timezone")}
      />
      <SelectField
        label="Default units"
        value={form.default_unit_system}
        onChange={(v) => {
          setForm((f) => ({ ...f, default_unit_system: v as Organization["default_unit_system"] }));
        }}
        options={[
          { value: "metric", label: "Metric (m, mm², °C)" },
          { value: "imperial", label: "Imperial (ft, AWG/kcmil, °F)" },
        ]}
      />
      <p className="text-sm text-slate-600">
        Registered country: {org.registration_country === "IN" ? "India" : "United States"}. Each
        project selects its own country pack; these are only defaults.
      </p>
      <div>
        <Button type="submit" busy={save.isPending}>
          {save.isPending ? "Saving…" : "Save settings"}
        </Button>
      </div>
    </form>
  );
}

export function SettingsPage() {
  const { membership } = useAuth();
  if (!membership) return null;
  return (
    <Card title="Organisation settings">
      <SettingsForm key={membership.organization.id} org={membership.organization} />
    </Card>
  );
}
