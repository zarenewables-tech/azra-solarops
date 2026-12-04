import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { App } from "./App";

it("always shows the engineering responsibility notice", () => {
  vi.spyOn(globalThis, "fetch").mockImplementation(() => new Promise<Response>(() => undefined));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <App />
    </QueryClientProvider>,
  );

  expect(screen.getByRole("heading", { name: "Azra SolarOps" })).toBeInTheDocument();
  expect(screen.getByText(/It is not the engineer of record/)).toBeInTheDocument();
  expect(
    screen.getByText(/requires sign-off by the organisation's authorised engineer/),
  ).toBeInTheDocument();
});
