import type { ReactNode } from "react";

export function AuthLayout({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-12">
      <main className="w-full max-w-md">
        <p className="mb-6 text-center text-xl font-bold tracking-tight">Azra SolarOps</p>
        <div className="rounded-xl bg-white p-8 shadow-sm">
          <h1 className="mb-6 text-lg font-semibold">{title}</h1>
          {children}
        </div>
      </main>
    </div>
  );
}
