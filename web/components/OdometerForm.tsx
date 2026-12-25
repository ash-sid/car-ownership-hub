"use client";

import { useId } from "react";
import { Field, inputClass, primaryButton, useSubmit } from "./FormBits";
import { optionalInt, optionalText } from "./ServiceFields";
import { localToday } from "@/lib/dates";

export function OdometerForm({ vehicleId }: { vehicleId: number }) {
  const id = useId();
  const { submit, error, busy } = useSubmit("POST", `garage/vehicles/${vehicleId}/odometer`);
  return (
    <form
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        submit({ km: optionalInt(f.get("km")), read_on: optionalText(f.get("read_on")) ?? localToday() }, e.currentTarget);
      }}
      className="rounded-2xl border border-line bg-card p-5"
    >
      <h3 className="font-serif text-xl font-bold">Add an odometer reading</h3>
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <Field label="Odometer (km)" htmlFor={`${id}-k`}><input id={`${id}-k`} name="km" inputMode="numeric" className={inputClass} /></Field>
        <Field label="Date" htmlFor={`${id}-d`} hint="Leave blank for today."><input id={`${id}-d`} name="read_on" type="date" className={inputClass} /></Field>
      </div>
      {error && <p role="alert" className="mt-3 text-sm font-medium text-danger-soft-ink">{error}</p>}
      <button type="submit" disabled={busy} className={`${primaryButton} mt-4`}>{busy ? "Saving" : "Add reading"}</button>
    </form>
  );
}
