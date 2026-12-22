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

export const optionalInt = (v: FormDataEntryValue | null) => (v === null || String(v).trim() === "" ? null : Number(v));
export const optionalText = (v: FormDataEntryValue | null) => (v === null || String(v).trim() === "" ? null : String(v).trim());
