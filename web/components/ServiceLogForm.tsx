"use client";

import { localToday } from "@/lib/dates";
import { useId } from "react";
import { Field, inputClass, primaryButton, useSubmit } from "./FormBits";
import { optionalInt, optionalText, readService, ServiceFields } from "./ServiceFields";
import type { ServiceType } from "@/lib/types";

export function ServiceLogForm({ vehicleId, types }: { vehicleId: number; types: ServiceType[] }) {
  const id = useId();
  const { submit, error, busy } = useSubmit("POST", `garage/vehicles/${vehicleId}/services`);
  return (
    <form
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        submit(
          { ...readService(f), serviced_on: optionalText(f.get("serviced_on")) ?? localToday(), km: optionalInt(f.get("km")), notes: optionalText(f.get("notes")) },
          e.currentTarget,
        );
      }}
      className="rounded-2xl border border-line bg-card p-5"
    >
      <h3 className="font-serif text-xl font-bold">Log a service</h3>
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <ServiceFields types={types} />
        <Field label="Date" htmlFor={`${id}-d`} hint="Leave blank for today."><input id={`${id}-d`} name="serviced_on" type="date" className={inputClass} /></Field>
        <Field label="Odometer (km)" htmlFor={`${id}-k`} hint="Also counts as an odometer reading."><input id={`${id}-k`} name="km" inputMode="numeric" className={inputClass} /></Field>
        <div className="sm:col-span-2"><Field label="Notes (optional)" htmlFor={`${id}-n`}><input id={`${id}-n`} name="notes" maxLength={2000} className={inputClass} /></Field></div>
      </div>
      {error && <p role="alert" className="mt-3 text-sm font-medium text-danger-soft-ink">{error}</p>}
      <button type="submit" disabled={busy} className={`${primaryButton} mt-4`}>{busy ? "Saving" : "Log service"}</button>
    </form>
  );
}
