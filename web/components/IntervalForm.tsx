"use client";

import { useId } from "react";
import { Field, inputClass, primaryButton, useSubmit } from "./FormBits";
import { optionalInt, optionalText, readService, ServiceFields } from "./ServiceFields";
import type { ServiceType } from "@/lib/types";

export function IntervalForm({ vehicleId, types }: { vehicleId: number; types: ServiceType[] }) {
  const id = useId();
  const { submit, error, busy } = useSubmit("POST", `garage/vehicles/${vehicleId}/intervals`);
  return (
    <form
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        submit(
          {
            ...readService(f),
            every_km: optionalInt(f.get("every_km")),
            every_months: optionalInt(f.get("every_months")),
            last_done_on: optionalText(f.get("last_done_on")),
            last_done_km: optionalInt(f.get("last_done_km")),
          },
          e.currentTarget,
        );
      }}
      className="rounded-2xl border border-line bg-card p-5"
    >
      <h3 className="font-serif text-xl font-bold">Track a service</h3>
      <p className="mt-1 text-sm text-muted">Set how often it is due. Whichever limit comes first counts, and we email you when it is due soon.</p>
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <ServiceFields types={types} />
        <Field label="Every (km)" htmlFor={`${id}-k`}><input id={`${id}-k`} name="every_km" inputMode="numeric" className={inputClass} /></Field>
        <Field label="Every (months)" htmlFor={`${id}-m`}><input id={`${id}-m`} name="every_months" inputMode="numeric" className={inputClass} /></Field>
        <Field label="Last done on" htmlFor={`${id}-d`} hint="Optional. Logs the service for you."><input id={`${id}-d`} name="last_done_on" type="date" className={inputClass} /></Field>
        <Field label="Odometer then (km)" htmlFor={`${id}-lk`}><input id={`${id}-lk`} name="last_done_km" inputMode="numeric" className={inputClass} /></Field>
      </div>
      {error && <p role="alert" className="mt-3 text-sm font-medium text-danger-soft-ink">{error}</p>}
      <button type="submit" disabled={busy} className={`${primaryButton} mt-4`}>{busy ? "Saving" : "Start tracking"}</button>
    </form>
  );
}
