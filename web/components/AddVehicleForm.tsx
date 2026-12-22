"use client";

import { useRouter } from "next/navigation";
import { useId, useState } from "react";
import { ApiError, apiSend } from "@/lib/api";
import { normalizeVin } from "@/lib/vin";

const input = "min-h-11 w-full rounded-lg border border-line bg-card px-3 text-base";

export function AddVehicleForm() {
  const router = useRouter();
  const id = useId();
  const [mode, setMode] = useState<"vin" | "car">("vin");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const nickname = String(f.get("nickname") ?? "").trim() || null;
    let body: Record<string, unknown>;
    if (mode === "vin") {
      const v = normalizeVin(String(f.get("vin") ?? ""));
      if ("error" in v) return setError(v.error);
      body = { vin: v.vin, nickname };
    } else {
      const make = String(f.get("make") ?? "").trim();
      const model = String(f.get("model") ?? "").trim();
      const year = Number(f.get("year"));
      if (!make || !model || !Number.isInteger(year) || year < 1900) return setError("Enter the make, model and a four digit year.");
      body = { make, model, year, nickname };
    }
    setBusy(true);
    setError(null);
    try {
      const car = await apiSend<{ id: number }>("POST", "garage/vehicles", body);
      router.push(`/garage/${car.id}`);
      router.refresh();
    } catch (err) {
      setBusy(false);
      setError(err instanceof ApiError ? (err.status === 429 ? `Too many requests. Try again in ${err.retryAfter ?? "a few"} seconds.` : err.detail) : "Could not add the car. Try again.");
    }
  }

  const tab = (active: boolean) => `min-h-11 rounded-full px-4 text-sm font-semibold ${active ? "bg-ink text-paper" : "text-muted hover:text-ink"}`;
  return (
    <form onSubmit={onSubmit} noValidate className="rounded-2xl border border-line bg-card p-5">
      <h2 className="font-serif text-xl font-bold">Add a car</h2>
      <div className="mb-4 mt-3 flex gap-2" role="group" aria-label="How to add the car">
        <button type="button" aria-pressed={mode === "vin"} className={tab(mode === "vin")} onClick={() => { setMode("vin"); setError(null); }}>By VIN</button>
        <button type="button" aria-pressed={mode === "car"} className={tab(mode === "car")} onClick={() => { setMode("car"); setError(null); }}>Make, model and year</button>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        {mode === "vin" ? (
          <div className="sm:col-span-2">
            <label htmlFor={`${id}-vin`} className="mb-1 block text-sm font-medium">VIN</label>
            <input id={`${id}-vin`} name="vin" autoComplete="off" spellCheck={false} className={input} />
          </div>
        ) : (
          <>
            {([["make", "Make"], ["model", "Model"], ["year", "Year"]] as const).map(([n, l]) => (
              <div key={n}>
                <label htmlFor={`${id}-${n}`} className="mb-1 block text-sm font-medium">{l}</label>
                <input id={`${id}-${n}`} name={n} autoComplete="off" inputMode={n === "year" ? "numeric" : undefined} className={input} />
              </div>
            ))}
          </>
        )}
        <div>
          <label htmlFor={`${id}-nick`} className="mb-1 block text-sm font-medium">Nickname (optional)</label>
          <input id={`${id}-nick`} name="nickname" maxLength={60} autoComplete="off" className={input} />
        </div>
      </div>
      {error && <p role="alert" className="mt-3 text-sm font-medium text-danger-soft-ink">{error}</p>}
      <button type="submit" disabled={busy} className="mt-4 inline-flex min-h-11 items-center rounded-lg bg-accent px-5 font-semibold text-accent-ink hover:opacity-90 disabled:opacity-60">
        {busy ? "Adding" : "Add to garage"}
      </button>
    </form>
  );
}
