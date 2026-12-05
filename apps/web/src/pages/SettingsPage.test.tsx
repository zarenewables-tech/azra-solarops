import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { ORG_ID, json, makeMe, mockApi, renderApp } from "../test/utils";

const org = `/api/v1/organizations/${ORG_ID}`;

describe("Organisation logo", () => {
  it("uploads a logo and shows it", async () => {
    const me = makeMe();
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(me),
      [`POST ${org}/logo`]: () =>
        json({ ...me.memberships[0]?.organization, logo_file_id: "logo-1" }),
    });
    renderApp("/settings");
    expect(await screen.findByText(/No logo is set/)).toBeInTheDocument();
    const upload = screen.getByRole("button", { name: "Upload logo" });
    expect(upload).toBeDisabled();
    // SYNTHETIC TEST FIXTURE — not a real logo.
    const file = new File(["\x89PNG synthetic"], "logo.png", { type: "image/png" });
    await userEvent.upload(screen.getByLabelText("Logo file"), file);
    await userEvent.click(upload);
    expect(await screen.findByText("Logo saved.")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /logo/ })).toHaveAttribute(
      "src",
      `${org}/logo?v=logo-1`,
    );
    const put = calls.find((c) => c.method === "POST");
    expect(put?.url).toBe(`${org}/logo`);
  });
});
