import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type SyntheticEvent } from "react";

import { identityApi, type MfaSetup, type MfaStatus } from "../api/identity";
import { useAuth } from "../auth/authState";
import { Alert, Badge, Button, Card, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";

/** Shown once, straight after the codes are made: the server keeps only their hashes. */
function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  return (
    <Card title="Your recovery codes">
      <Alert tone="warning">
        Save these codes somewhere safe now, such as a password manager or a printed sheet kept in a
        locked drawer. Each code works once, if you lose your phone. They will not be shown again.
      </Alert>
      <ul aria-label="Recovery codes" className="my-4 grid grid-cols-2 gap-2 font-mono text-sm">
        {codes.map((c) => (
          <li key={c} className="rounded bg-slate-100 px-2 py-1">
            {c}
          </li>
        ))}
      </ul>
      <Button onClick={onDone}>I have saved them</Button>
    </Card>
  );
}

/** Password plus a current code, as the API asks for every change to two-step sign-in. */
function ConfirmForm({
  submitLabel,
  variant,
  busy,
  error,
  onSubmit,
}: {
  submitLabel: string;
  variant?: "primary" | "danger";
  busy: boolean;
  error: unknown;
  onSubmit: (password: string, code: string) => void;
}) {
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    onSubmit(password, code);
  };
  return (
    <form onSubmit={submit} className="max-w-sm space-y-3" noValidate>
      {error ? <Alert tone="error">{errorText(error)}</Alert> : null}
      <TextField
        label="Your password"
        type="password"
        autoComplete="current-password"
        required
        value={password}
        onChange={(e) => {
          setPassword(e.target.value);
        }}
      />
      <TextField
        label="Code from your authenticator app"
        autoComplete="one-time-code"
        inputMode="numeric"
        required
        value={code}
        onChange={(e) => {
          setCode(e.target.value);
        }}
      />
      <Button type="submit" variant={variant ?? "primary"} busy={busy}>
        {submitLabel}
      </Button>
    </form>
  );
}

function SetupCard({ onEnabled }: { onEnabled: (codes: string[]) => void }) {
  const [setup, setSetup] = useState<MfaSetup | null>(null);
  const start = useMutation({
    mutationFn: identityApi.mfaSetup,
    onSuccess: setSetup,
  });
  const enable = useMutation({
    mutationFn: ({ password, code }: { password: string; code: string }) =>
      identityApi.mfaEnable(password, code),
    onSuccess: (data) => {
      onEnabled(data.recovery_codes);
    },
  });

  if (!setup) {
    return (
      <div className="space-y-3">
        {start.isError ? <Alert tone="error">{errorText(start.error)}</Alert> : null}
        <Button
          busy={start.isPending}
          onClick={() => {
            start.mutate();
          }}
        >
          Set up two-step sign-in
        </Button>
      </div>
    );
  }
  return (
    <div className="space-y-4">
      <ol className="list-decimal space-y-2 pl-5 text-sm text-slate-700">
        <li>
          Open an authenticator app on your phone (for example Google Authenticator, Microsoft
          Authenticator or 1Password) and scan this code.
        </li>
        <li>Enter your password and the 6-digit code the app now shows.</li>
      </ol>
      <img
        src={setup.qr_code}
        alt="QR code to add Azra SolarOps to your authenticator app"
        className="h-48 w-48 rounded border border-slate-200 bg-white p-2"
      />
      <p className="text-sm text-slate-600">
        Can&apos;t scan? Type this key into the app instead:{" "}
        <code className="rounded bg-slate-100 px-1 font-mono break-all">{setup.secret}</code>
      </p>
      <ConfirmForm
        submitLabel="Turn on two-step sign-in"
        busy={enable.isPending}
        error={enable.isError ? enable.error : null}
        onSubmit={(password, code) => {
          enable.mutate({ password, code });
        }}
      />
    </div>
  );
}

function EnabledCard({
  status,
  onCodes,
  onDisabled,
}: {
  status: MfaStatus;
  onCodes: (codes: string[]) => void;
  onDisabled: () => void;
}) {
  const [action, setAction] = useState<"none" | "codes" | "disable">("none");
  const regenerate = useMutation({
    mutationFn: ({ password, code }: { password: string; code: string }) =>
      identityApi.mfaRecoveryCodes(password, code),
    onSuccess: (data) => {
      setAction("none");
      onCodes(data.recovery_codes);
    },
  });
  const disable = useMutation({
    mutationFn: ({ password, code }: { password: string; code: string }) =>
      identityApi.mfaDisable(password, code),
    onSuccess: () => {
      setAction("none");
      onDisabled();
    },
  });
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-700">
        <Badge tone="success">On</Badge>{" "}
        {status.enabled_at
          ? `since ${new Date(status.enabled_at).toLocaleDateString("en-GB")}`
          : null}
        {" · "}
        {status.recovery_codes_left} recovery code(s) left
      </p>
      {status.recovery_codes_left <= 2 ? (
        <Alert tone="warning">
          You are running out of recovery codes. Make new ones so you can still sign in if you lose
          your phone.
        </Alert>
      ) : null}
      {action === "none" ? (
        <div className="flex flex-wrap gap-2">
          <Button
            variant="secondary"
            onClick={() => {
              setAction("codes");
            }}
          >
            Make new recovery codes
          </Button>
          <Button
            variant="danger"
            onClick={() => {
              setAction("disable");
            }}
          >
            Turn off two-step sign-in
          </Button>
        </div>
      ) : (
        <div className="space-y-3">
          <p className="text-sm text-slate-700">
            {action === "codes"
              ? "Your old recovery codes will stop working."
              : status.required_for_platform_admin
                ? "Azra admin pages need two-step sign-in, so you will lose access to them."
                : "Your account will be protected by your password only."}
          </p>
          <ConfirmForm
            submitLabel={action === "codes" ? "Make new codes" : "Turn off"}
            variant={action === "codes" ? "primary" : "danger"}
            busy={action === "codes" ? regenerate.isPending : disable.isPending}
            error={
              action === "codes"
                ? regenerate.isError
                  ? regenerate.error
                  : null
                : disable.isError
                  ? disable.error
                  : null
            }
            onSubmit={(password, code) => {
              if (action === "codes") regenerate.mutate({ password, code });
              else disable.mutate({ password, code });
            }}
          />
          <Button
            variant="secondary"
            onClick={() => {
              setAction("none");
              regenerate.reset();
              disable.reset();
            }}
          >
            Cancel
          </Button>
        </div>
      )}
    </div>
  );
}

export function AccountPage() {
  const { me, setMe } = useAuth();
  const qc = useQueryClient();
  const [codes, setCodes] = useState<string[] | null>(null);
  const status = useQuery({ queryKey: ["mfa-status"], queryFn: identityApi.mfaStatus });

  const refresh = (enabled: boolean) => {
    void qc.invalidateQueries({ queryKey: ["mfa-status"] });
    if (me) setMe({ ...me, user: { ...me.user, mfa_enabled: enabled } });
  };

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">My account</h1>
      {me ? (
        <Card title="Profile">
          <dl className="grid gap-2 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-slate-500">Name</dt>
              <dd>{me.user.full_name}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Email</dt>
              <dd>{me.user.email}</dd>
            </div>
          </dl>
        </Card>
      ) : null}
      {codes ? (
        <RecoveryCodes
          codes={codes}
          onDone={() => {
            setCodes(null);
          }}
        />
      ) : null}
      <Card title="Two-step sign-in">
        <p className="mb-4 text-sm text-slate-600">
          After your password, you also enter a code from an app on your phone. Someone who learns
          your password still cannot sign in.
        </p>
        {status.isPending ? (
          <p className="text-sm text-slate-600" role="status">
            Loading…
          </p>
        ) : status.isError ? (
          <Alert tone="error">{errorText(status.error)}</Alert>
        ) : (
          <>
            {!status.data.enabled && status.data.required_for_platform_admin ? (
              <div className="mb-4">
                <Alert tone="warning">
                  You are an Azra administrator. Azra admin pages stay locked until you turn on
                  two-step sign-in.
                </Alert>
              </div>
            ) : null}
            {status.data.enabled ? (
              <EnabledCard
                status={status.data}
                onCodes={setCodes}
                onDisabled={() => {
                  refresh(false);
                }}
              />
            ) : (
              <SetupCard
                onEnabled={(c) => {
                  setCodes(c);
                  refresh(true);
                }}
              />
            )}
          </>
        )}
      </Card>
    </div>
  );
}
