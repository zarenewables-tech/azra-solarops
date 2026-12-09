import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { json, makeMe, mockApi, renderApp } from "../test/utils";

// SYNTHETIC TEST FIXTURE — not real credentials or secrets.
const SETUP = {
  secret: "JBSWY3DPEHPK3PXP",
  otpauth_uri: "otpauth://totp/Azra%20SolarOps:asha%40example.com?secret=JBSWY3DPEHPK3PXP",
  qr_code: "data:image/svg+xml;base64,PHN2Zy8+",
};
const CODES = ["aaaaa-bbbbb", "ccccc-ddddd"];
const health = {
  "GET /api/v1/health": () =>
    json({ status: "ok", service: "x", version: "0.1.0", environment: "test", git_commit: "abc" }),
  "GET /api/v1/health/ready": () => json({ status: "ok", checks: [] }),
};
const off = { enabled: false, enabled_at: null, recovery_codes_left: 0 };

beforeEach(() => {
  localStorage.clear();
  document.cookie = "azra_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

describe("two-step sign-in", () => {
  it("asks for the code after the password and then signs in", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json({ detail: "Sign in required." }, 401),
      "POST /api/v1/auth/login": () =>
        json({ mfa_required: true, challenge: "mfa1.signed-challenge", expires_in_seconds: 300 }),
      "POST /api/v1/auth/mfa/verify": () => json(makeMe()),
      ...health,
    });
    renderApp("/login");

    await userEvent.type(await screen.findByLabelText("Email"), "asha@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "a-long-password");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("heading", { name: "Two-step sign-in" })).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Code"), "123456");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));

    expect(await screen.findByRole("heading", { name: "Welcome, Asha Rao" })).toBeInTheDocument();
    expect(calls.find((c) => c.url.endsWith("/mfa/verify"))?.body).toEqual({
      challenge: "mfa1.signed-challenge",
      code: "123456",
    });
  });

  it("shows the error for a wrong code and lets the user start again", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json({ detail: "Sign in required." }, 401),
      "POST /api/v1/auth/login": () =>
        json({ mfa_required: true, challenge: "mfa1.signed-challenge", expires_in_seconds: 300 }),
      "POST /api/v1/auth/mfa/verify": () => json({ detail: "That code is not valid." }, 401),
    });
    renderApp("/login");

    await userEvent.type(await screen.findByLabelText("Email"), "asha@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "a-long-password");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await userEvent.type(await screen.findByLabelText("Code"), "000000");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("That code is not valid.");
    await userEvent.click(screen.getByRole("button", { name: "Start again" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });
});

describe("My account page", () => {
  it("sets up two-step sign-in and shows the recovery codes once", async () => {
    let enabled = false;
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      "GET /api/v1/auth/mfa": () =>
        json(
          enabled
            ? {
                enabled: true,
                enabled_at: "2026-12-09T05:00:00Z",
                recovery_codes_left: 10,
                required_for_platform_admin: false,
              }
            : { ...off, required_for_platform_admin: false },
        ),
      "POST /api/v1/auth/mfa/setup": () => json(SETUP),
      "POST /api/v1/auth/mfa/enable": () => {
        enabled = true;
        return json({ recovery_codes: CODES });
      },
    });
    renderApp("/account");

    await userEvent.click(await screen.findByRole("button", { name: "Set up two-step sign-in" }));
    expect(await screen.findByRole("img", { name: /QR code/ })).toHaveAttribute(
      "src",
      SETUP.qr_code,
    );
    expect(screen.getByText(SETUP.secret)).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Your password"), "a-long-password");
    await userEvent.type(screen.getByLabelText("Code from your authenticator app"), "123456");
    await userEvent.click(screen.getByRole("button", { name: "Turn on two-step sign-in" }));

    const list = await screen.findByRole("list", { name: "Recovery codes" });
    expect(
      within(list)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual(CODES);
    expect(calls.find((c) => c.url.endsWith("/mfa/enable"))?.body).toEqual({
      password: "a-long-password",
      code: "123456",
    });
    expect(await screen.findByText(/10 recovery code\(s\) left/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "I have saved them" }));
    expect(screen.queryByRole("list", { name: "Recovery codes" })).not.toBeInTheDocument();
  });

  it("warns an Azra admin that admin pages stay locked until it is on", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      "GET /api/v1/auth/mfa": () => json({ ...off, required_for_platform_admin: true }),
    });
    renderApp("/account");

    expect(await screen.findByText(/Azra admin pages stay locked/)).toBeInTheDocument();
  });

  it("turns two-step sign-in off after password and code, showing errors", async () => {
    let enabled = true;
    let attempts = 0;
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      "GET /api/v1/auth/mfa": () =>
        json(
          enabled
            ? {
                enabled: true,
                enabled_at: "2026-12-09T05:00:00Z",
                recovery_codes_left: 1,
                required_for_platform_admin: false,
              }
            : { ...off, required_for_platform_admin: false },
        ),
      "POST /api/v1/auth/mfa/disable": () => {
        attempts += 1;
        if (attempts === 1) return json({ detail: "Password or code is not correct." }, 400);
        enabled = false;
        return new Response(null, { status: 204 });
      },
    });
    renderApp("/account");

    expect(await screen.findByText(/running out of recovery codes/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Turn off two-step sign-in" }));
    await userEvent.type(screen.getByLabelText("Your password"), "a-long-password");
    await userEvent.type(screen.getByLabelText("Code from your authenticator app"), "111111");
    await userEvent.click(screen.getByRole("button", { name: "Turn off" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Password or code is not correct.");

    await userEvent.click(screen.getByRole("button", { name: "Turn off" }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Set up two-step sign-in" })).toBeInTheDocument();
    });
  });
});
