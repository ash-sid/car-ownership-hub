export type VinResult = { vin: string } | { error: string };

/** Tidy a pasted VIN and catch typos the API would reject anyway. */
export function normalizeVin(input: string): VinResult {
  const vin = input.replace(/[\s-]/g, "").toUpperCase();
  if (!vin) return { error: "Enter a VIN." };
  if (vin.length !== 17) return { error: `A VIN has 17 characters. This one has ${vin.length}.` };
  if (/[IOQ]/.test(vin)) return { error: "A VIN never contains the letters I, O or Q." };
  if (!/^[A-Z0-9]{17}$/.test(vin)) return { error: "A VIN uses only letters and numbers." };
  return { vin };
}
