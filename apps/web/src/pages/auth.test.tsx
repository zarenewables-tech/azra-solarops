import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { json, makeMe, mockApi, renderApp } from "../test/utils";

const health = {
  "GET /api/v1/health": () =>
    json({ status: "ok", service: "x", version: "0.1.0", environment: "test", git_commit: "abc" }),
  "GET /api/v1/health/ready": () => json({ status: "ok", checks: [] }),
};

beforeEach(() => {
  localStorage.clear();
  document.cookie = "azra_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

describe("sign-in flow", () => {
  it("sends signed-out visitors to the sign-in page", async () => {
    mockApi({ "GET /api/v1/auth/me": () => json({ detail: "Sign in required." }, 401) });
    renderApp("/team");

    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("signs in and shows the dashboard", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json({ detail: "Sign in required." }, 401),
      "POST /api/v1/auth/login": () => json(makeMe()),
      ...health,
    });
    renderApp("/login");

    await userEvent.type(await screen.findByLabelText("Email"), "asha@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "a-long-password");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("heading", { name: "Welcome, Asha Rao" })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      email: "asha@example.com",
      password: "a-long-password",
    });
  });

  it("shows the API's error message when sign-in fails", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json({ detail: "Sign in required." }, 401),
      "POST /api/v1/auth/login": () => json({ detail: "Invalid email or password." }, 401),
    });
    renderApp("/login");

    await userEvent.type(await screen.findByLabelText("Email"), "asha@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "wrong");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password.");
  });

  it("shows field validation errors from sign-up", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json({ detail: "Sign in required." }, 401),
      "POST /api/v1/auth/signup": () => json({ detail: "Use at least 12 characters." }, 422),
    });
    renderApp("/signup");

    await userEvent.type(await screen.findByLabelText("Your full name"), "Asha Rao");
    await userEvent.type(screen.getByLabelText("Work email"), "asha@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "short");
    await userEvent.type(screen.getByLabelText("Company name"), "Sunrise EPC");
    await userEvent.selectOptions(screen.getByLabelText("Company registered in"), "US");
    await userEvent.click(screen.getByRole("checkbox"));
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Use at least 12 characters.");
    const body = calls.find((c) => c.method === "POST")?.body as Record<string, unknown>;
    expect(body).toMatchObject({
      country_code: "US",
      accept_terms: true,
      organization_name: "Sunrise EPC",
    });
    expect(typeof body.timezone).toBe("string");
  });

  it("sends the CSRF token when signing out", async () => {
    document.cookie = "azra_csrf=csrf-from-cookie";
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      "POST /api/v1/auth/logout": () => json(null, 204),
      ...health,
    });
    renderApp("/");

    await userEvent.click(await screen.findByRole("button", { name: "Sign out" }));

    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    const logout = calls.find((c) => c.url === "/api/v1/auth/logout");
    expect(logout?.headers["X-CSRF-Token"]).toBe("csrf-from-cookie");
  });
});

describe("invitation page", () => {
  it("asks a new person for name and password, then joins", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json({ detail: "Sign in required." }, 401),
      "GET /api/v1/invitations/lookup": () =>
        json({
          organization_name: "Sunrise EPC",
          email: "ravi@example.com",
          role: "design_engineer",
          role_label: "Design Engineer",
          account_exists: false,
        }),
      "POST /api/v1/invitations/accept": () => json(makeMe("design_engineer", "Design Engineer")),
      ...health,
    });
    renderApp("/invite?token=tok-1234567890");

    expect(
      await screen.findByText(
        (_, el) =>
          el?.tagName === "P" &&
          el.textContent === "You are invited to join Sunrise EPC as Design Engineer.",
      ),
    ).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Your full name"), "Ravi");
    await userEvent.type(screen.getByLabelText("Choose a password"), "a-long-password");
    await userEvent.click(screen.getByRole("button", { name: "Create account and join" }));

    await waitFor(() => {
      expect(calls.find((c) => c.method === "POST")?.body).toEqual({
        token: "tok-1234567890",
        full_name: "Ravi",
        password: "a-long-password",
      });
    });
    expect(await screen.findByRole("heading", { name: "Welcome, Asha Rao" })).toBeInTheDocument();
  });

  it("tells someone with an account to sign in first", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json({ detail: "Sign in required." }, 401),
      "GET /api/v1/invitations/lookup": () =>
        json({
          organization_name: "Sunrise EPC",
          email: "ravi@example.com",
          role: "design_engineer",
          role_label: "Design Engineer",
          account_exists: true,
        }),
    });
    renderApp("/invite?token=tok-1234567890");

    expect(await screen.findByRole("link", { name: "Sign in to accept" })).toBeInTheDocument();
  });

  it("explains an invalid invitation", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json({ detail: "Sign in required." }, 401),
      "GET /api/v1/invitations/lookup": () =>
        json({ detail: "This invitation is invalid, expired or already used." }, 400),
    });
    renderApp("/invite?token=tok-1234567890");

    expect(await screen.findByRole("alert")).toHaveTextContent("invalid, expired or already used");
  });
});
