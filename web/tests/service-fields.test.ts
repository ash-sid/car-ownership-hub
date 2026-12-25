import { describe, expect, it } from "vitest";
import { optionalInt } from "@/components/ServiceFields";

describe("optionalInt", () => {
  it.each([
    ["150000", 150000],
    ["150,000", 150000],
    ["150 000", 150000],
    ["  6 ", 6],
  ])("reads %s", (text, number) => expect(optionalInt(text)).toBe(number));

  it("treats blank as not given", () => {
    expect(optionalInt("")).toBeNull();
    expect(optionalInt("  ")).toBeNull();
    expect(optionalInt(null)).toBeNull();
  });

  it("passes unreadable text on, so the API can say what is wrong", () => {
    expect(optionalInt("about 10k")).toBe("about 10k");
    expect(optionalInt("-5")).toBe("-5");
    expect(optionalInt("1.5")).toBe("1.5");
  });
});
