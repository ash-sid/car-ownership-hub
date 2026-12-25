import { describe, expect, it } from "vitest";
import { localToday } from "@/lib/dates";

describe("localToday", () => {
  it("uses the visitor's calendar day, padded", () => {
    expect(localToday(new Date(2026, 0, 5, 23, 30))).toBe("2026-01-05");
    expect(localToday(new Date(2026, 11, 25, 0, 5))).toBe("2026-12-25");
  });
});
