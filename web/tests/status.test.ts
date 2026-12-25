import { describe, expect, it } from "vitest";
import { dueText, statusBadge } from "@/lib/maintenance";

describe("statusBadge", () => {
  it.each([
    ["ok", "On track"],
    ["due_soon", "Due soon"],
    ["overdue", "Overdue"],
    ["no_history", "Not logged yet"],
    ["needs_km", "Needs an odometer reading"],
  ] as const)("labels %s in words, not colour alone", (status, label) => {
    expect(statusBadge(status).label).toBe(label);
  });

  it("uses a distinct tone for each urgent state", () => {
    expect(statusBadge("overdue").tone).toBe("danger");
    expect(statusBadge("due_soon").tone).toBe("warn");
    expect(statusBadge("ok").tone).toBe("ok");
    expect(statusBadge("no_history").tone).toBe("neutral");
  });
});

describe("dueText", () => {
  it("combines date and km", () => {
    expect(dueText({ due_on: "2027-03-01", due_km: 90000, status: "ok" })).toBe("Due 1 Mar 2027 or at 90,000 km");
  });
  it("handles one limit or none", () => {
    expect(dueText({ due_on: "2027-03-01", due_km: null, status: "ok" })).toBe("Due 1 Mar 2027");
    expect(dueText({ due_on: null, due_km: 90000, status: "ok" })).toBe("Due at 90,000 km");
    expect(dueText({ due_on: null, due_km: null, status: "no_history" })).toBe("Log it once to start the countdown");
    expect(dueText({ due_on: null, due_km: null, status: "needs_km" })).toContain("odometer reading");
  });
});
