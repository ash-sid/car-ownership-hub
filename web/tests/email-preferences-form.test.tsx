// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EmailPreferencesForm } from "@/components/EmailPreferencesForm";

const all = { emails_enabled: true, email_recalls: true, email_reminders: true, email_spikes: true };
let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
    const sent = init?.body ? JSON.parse(String(init.body)) : {};
    return Response.json({ ...all, ...sent });
  });
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("EmailPreferencesForm", () => {
  it("sends only the switch that changed", async () => {
    render(<EmailPreferencesForm initial={all} />);
    await userEvent.click(screen.getByRole("switch", { name: /complaint spikes/i }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/auth/me/email-preferences");
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(init.body)).toEqual({ email_spikes: false });
  });

  it("disables the three kinds while the master switch is off", async () => {
    render(<EmailPreferencesForm initial={{ ...all, emails_enabled: false }} />);
    for (const name of [/recall alerts/i, /service reminders/i, /complaint spikes/i]) {
      expect(screen.getByRole("switch", { name })).toBeDisabled();
    }
    expect(screen.getByRole("switch", { name: /all emails/i })).toBeEnabled();
  });

  it("puts the switch back and says so when saving fails", async () => {
    fetchMock.mockResolvedValueOnce(Response.json({ detail: "Nope" }, { status: 500 }));
    render(<EmailPreferencesForm initial={all} />);
    await userEvent.click(screen.getByRole("switch", { name: /recall alerts/i }));
    await screen.findByRole("alert");
    expect(screen.getByRole("switch", { name: /recall alerts/i })).toBeChecked();
  });
});
