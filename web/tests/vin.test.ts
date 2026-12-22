import { describe, expect, it } from "vitest";
import { normalizeVin } from "@/lib/vin";

describe("normalizeVin", () => {
  it("upper-cases", () => {
    expect(normalizeVin("1hgcm82633a004352")).toEqual({ vin: "1HGCM82633A004352" });
  });
  it("trims and removes inner spaces and dashes", () => {
    expect(normalizeVin(" 1HGCM 82633A-004352 ")).toEqual({ vin: "1HGCM82633A004352" });
  });
  it("rejects the wrong length", () => {
    expect(normalizeVin("1HGCM82633A00435")).toEqual({ error: "A VIN has 17 characters. This one has 16." });
  });
  it("rejects I, O and Q", () => {
    expect(normalizeVin("1HGCM82633A0043I2")).toEqual({ error: "A VIN never contains the letters I, O or Q." });
  });
  it("asks for input when empty", () => {
    expect(normalizeVin("  ")).toEqual({ error: "Enter a VIN." });
  });
});
