import { useQuery } from "@tanstack/react-query";

import { fetchLiveness, fetchReadiness, type DependencyStatus } from "../api/health";

type Tone = "ok" | "error" | "pending";

const toneClasses: Record<Tone, string> = {
  ok: "bg-emerald-50 text-emerald-800 ring-emerald-600/20",
  error: "bg-red-50 text-red-800 ring-red-600/20",
  pending: "bg-slate-100 text-slate-700 ring-slate-500/20",
};

function Badge({ tone, children }: { tone: Tone; children: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-md px-2 py-1 text-xs font-semibold ring-1 ring-inset ${toneClasses[tone]}`}
    >
      {children}
    </span>
  );
}

function DependencyRow({ check }: { check: DependencyStatus }) {
  const ok = check.status === "ok";
  return (
    <li className="flex items-center justify-between py-2">
      <span className="font-medium capitalize">{check.name}</span>
      <span className="flex items-center gap-3 text-sm text-slate-600">
        <span>{check.latency_ms.toFixed(1)} ms</span>
        {!ok && check.detail ? <span className="text-red-700">{check.detail}</span> : null}
        <Badge tone={ok ? "ok" : "error"}>{ok ? "Reachable" : "Unreachable"}</Badge>
      </span>
    </li>
  );
}

export function SystemStatus() {
  const liveness = useQuery({
    queryKey: ["health", "liveness"],
    queryFn: ({ signal }) => fetchLiveness(signal),
    retry: false,
  });
  const readiness = useQuery({
    queryKey: ["health", "readiness"],
    queryFn: ({ signal }) => fetchReadiness(signal),
    retry: false,
  });

  const refreshing = liveness.isFetching || readiness.isFetching;
  const refresh = () => {
    void liveness.refetch();
    void readiness.refetch();
  };

  return (
    <section aria-labelledby="system-status-heading" className="rounded-xl bg-white p-6 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="system-status-heading" className="text-lg font-semibold">
          System status
        </h2>
        <button
          type="button"
          onClick={refresh}
          disabled={refreshing}
          className="rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {refreshing ? "Checking…" : "Check again"}
        </button>
      </div>

      <div className="mt-4" aria-live="polite">
        <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-500">API</h3>
        {liveness.isPending ? (
          <p className="mt-2 text-slate-600">Checking API…</p>
        ) : liveness.isError ? (
          <p role="alert" className="mt-2 text-red-700">
            API unavailable: {liveness.error.message}
          </p>
        ) : (
          <dl className="mt-2 grid grid-cols-2 gap-x-6 gap-y-1 text-sm sm:grid-cols-4">
            <div>
              <dt className="text-slate-500">Status</dt>
              <dd>
                <Badge tone="ok">Running</Badge>
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Version</dt>
              <dd className="font-mono">{liveness.data.version}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Environment</dt>
              <dd className="font-mono">{liveness.data.environment}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Commit</dt>
              <dd className="font-mono">{liveness.data.git_commit.slice(0, 12)}</dd>
            </div>
          </dl>
        )}
      </div>

      <div className="mt-6" aria-live="polite">
        <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
          Dependencies
        </h3>
        {readiness.isPending ? (
          <p className="mt-2 text-slate-600">Checking database and cache…</p>
        ) : readiness.isError ? (
          <p role="alert" className="mt-2 text-red-700">
            Readiness check failed: {readiness.error.message}
          </p>
        ) : readiness.data.checks.length === 0 ? (
          <p className="mt-2 text-slate-600">No dependency checks are configured.</p>
        ) : (
          <ul className="mt-2 divide-y divide-slate-100">
            {readiness.data.checks.map((check) => (
              <DependencyRow key={check.name} check={check} />
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
