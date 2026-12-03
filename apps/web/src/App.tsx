import { SystemStatus } from "./components/SystemStatus";

export function App() {
  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-4xl items-center justify-between px-4 py-4">
          <h1 className="text-xl font-bold tracking-tight">Azra SolarOps</h1>
          <span className="text-sm text-slate-500">Sprint 0 · foundation</span>
        </div>
      </header>

      <main className="mx-auto max-w-4xl space-y-6 px-4 py-8">
        <SystemStatus />

        <section
          aria-labelledby="engineering-notice-heading"
          className="rounded-xl border border-amber-300 bg-amber-50 p-6 text-amber-950"
        >
          <h2 id="engineering-notice-heading" className="font-semibold">
            Engineering responsibility
          </h2>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
            <li>This platform assists design production. It is not the engineer of record.</li>
            <li>A calculation PASS is not an authority approval or a complete design review.</li>
            <li>
              Adopted codes, utility, AHJ and DISCOM requirements must be verified for each site and
              submission date.
            </li>
            <li>
              Every issued package requires sign-off by the organisation's authorised engineer.
            </li>
          </ul>
        </section>
      </main>
    </div>
  );
}
