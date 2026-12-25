import { describe, expect, it } from "vitest";
import { loginUrl, safeNext } from "@/lib/redirect";

describe("safeNext", () => {
  it("keeps a same-site path with its query", () => {
    expect(safeNext("/garage/3?tab=recalls")).toBe("/garage/3?tab=recalls");
  });
  it("falls back for missing values", () => {
    expect(safeNext(null)).toBe("/garage");
    expect(safeNext("")).toBe("/garage");
  });
  it.each([
    "https://evil.example",
    "//evil.example",
    "/\\evil.example",
    "garage",
    "javascript:alert(1)",
    "/\t/evil.example",
    "/\n/evil.example",
    "/\t\\evil.example",
  ])(
    "rejects %s",
    (bad) => expect(safeNext(bad)).toBe("/garage"),
  );
});

describe("loginUrl", () => {
  it("returns the visitor to where they were going", () => {
    expect(loginUrl("/settings", "")).toBe("/login?next=%2Fsettings");
    expect(loginUrl("/garage/2", "?tab=maintenance")).toBe("/login?next=%2Fgarage%2F2%3Ftab%3Dmaintenance");
  });
});
