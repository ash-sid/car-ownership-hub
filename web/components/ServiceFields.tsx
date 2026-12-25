"use client";

import { useId, useState } from "react";
import { Field, inputClass } from "./FormBits";
import type { ServiceType } from "@/lib/types";

/** The service type select, plus a label box when "other" is chosen. */
export function ServiceFields({ types }: { types: ServiceType[] }) {
  const id = useId();
  const [type, setType] = useState(types[0]?.value ?? "oil_change");
  return (
    <>
      <Field label="Service" htmlFor={`${id}-t`}>
        <select id={`${id}-t`} name="service_type" value={type} onChange={(e) => setType(e.target.value)} className={inputClass}>
          {types.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
        </select>
      </Field>
      {type === "other" && (
        <Field label="Name of the service" htmlFor={`${id}-l`}>
          <input id={`${id}-l`} name="label" required maxLength={60} className={inputClass} />
        </Field>
      )}
    </>
  );
}

export function readService(f: FormData) {
  const type = String(f.get("service_type"));
  return { service_type: type, label: type === "other" ? String(f.get("label") ?? "").trim() : null };
}

/** A whole number typed the way the page shows them ("150,000" or "150 000"). Text that
 * isn't a number is sent as typed, so the API explains what is wrong; JSON.stringify would
 * turn NaN into null and the field would be saved as empty without a word. */
export function optionalInt(v: FormDataEntryValue | null): number | string | null {
  const text = v === null ? "" : String(v).trim();
  if (text === "") return null;
  const cleaned = text.replace(/[,\s_]/g, "");
  return /^\d+$/.test(cleaned) ? Number(cleaned) : text;
}
export const optionalText = (v: FormDataEntryValue | null) => (v === null || String(v).trim() === "" ? null : String(v).trim());
