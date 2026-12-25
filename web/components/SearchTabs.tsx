"use client";

import { useRouter } from "next/navigation";
import { useId, useState } from "react";
import { normalizeVin } from "@/lib/vin";

const input =
  "min-h-11 w-full rounded-lg border border-control bg-card px-3 text-base placeholder:text-muted";
const button =
  "inline-flex min-h-11 items-center justify-center rounded-lg bg-accent px-5 font-semibold text-accent-ink hover:opacity-90";

export function SearchTabs({ initialTab = "vin" }: { initialTab?: "vin" | "car" }) {
  const [tab, setTab] = useState(initialTab);
  const router = useRouter();
  const id = useId();
  const [error, setError] = useState<string | null>(null);

  function onVin(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const result = normalizeVin(String(new FormData(e.currentTarget).get("vin") ?? ""));
    if ("error" in result) return setError(result.error);
    setError(null);
    router.push(`/check?vin=${result.vin}`);
  }

  function onCar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const make = String(f.get("make") ?? "").trim();
    const model = String(f.get("model") ?? "").trim();
    const year = Number(f.get("year"));
    if (!make || !model || !Number.isInteger(year) || year < 1950 || year > 2100) {
      return setError("Enter the make, model and a four digit year.");
    }
    setError(null);
    router.push(`/check?${new URLSearchParams({ make, model, year: String(year) })}`);
  }

  const tabClass = (active: boolean) =>
    `min-h-11 rounded-full px-4 text-sm font-semibold ${active ? "bg-ink text-paper" : "text-muted hover:text-ink"}`;

  return (
    <div>
      <div role="tablist" aria-label="How to look up a car" className="mb-4 flex gap-2">
        <button
          role="tab"
          id={`${id}-vin`}
          aria-selected={tab === "vin"}
          aria-controls={`${id}-panel`}
          className={tabClass(tab === "vin")}
          onClick={() => { setTab("vin"); setError(null); }}
        >
          I have the VIN
        </button>
        <button
          role="tab"
          id={`${id}-car`}
          aria-selected={tab === "car"}
          aria-controls={`${id}-panel`}
          className={tabClass(tab === "car")}
          onClick={() => { setTab("car"); setError(null); }}
        >
          Make, model and year
        </button>
      </div>

      <div id={`${id}-panel`} role="tabpanel" aria-labelledby={`${id}-${tab}`}>
        {tab === "vin" ? (
          <form onSubmit={onVin} noValidate className="flex flex-col gap-2 sm:flex-row">
            <div className="flex-1">
              <label htmlFor={`${id}-v`} className="mb-1 block text-sm font-medium">
                Vehicle identification number (VIN), on the dashboard or door sticker
              </label>
              <input id={`${id}-v`} name="vin" autoComplete="off" autoCapitalize="characters" spellCheck={false}
                placeholder="17 characters" className={input}
                aria-invalid={Boolean(error)} aria-describedby={error ? `${id}-err` : undefined} />
            </div>
            <button type="submit" className={`${button} sm:mt-6`}>Check this car</button>
          </form>
        ) : (
          <form onSubmit={onCar} noValidate className="grid gap-2 sm:grid-cols-[1fr_1fr_6rem_auto]">
            {[
              ["make", "Make", "Honda"],
              ["model", "Model", "CR-V"],
              ["year", "Year", "2017"],
            ].map(([name, label, ph]) => (
              <div key={name}>
                <label htmlFor={`${id}-${name}`} className="mb-1 block text-sm font-medium">{label}</label>
                <input id={`${id}-${name}`} name={name} placeholder={ph} className={input}
                  inputMode={name === "year" ? "numeric" : undefined} autoComplete="off" />
              </div>
            ))}
            <button type="submit" className={`${button} sm:mt-6`}>Check</button>
          </form>
        )}
        {error && (
          <p id={`${id}-err`} role="alert" className="mt-2 text-sm font-medium text-danger-soft-ink">
            {error}
          </p>
        )}
      </div>
    </div>
  );
}
