"use client";

import { useId, useState } from "react";
import { ApiError, apiSend } from "@/lib/api";
import type { EmailPreferences } from "@/lib/types";

type Key = keyof EmailPreferences;

const ROWS: { key: Key; label: string; help: string; kind: boolean }[] = [
  { key: "emails_enabled", label: "All emails", help: "Turn this off to stop every email below at once.", kind: false },
  { key: "email_recalls", label: "Recall alerts", help: "When a new recall applies to a car in your garage. A recall that arrives while this is off is listed in the next recall email after you turn it back on.", kind: true },
  { key: "email_reminders", label: "Service reminders", help: "When an oil change or other service you track is due soon or overdue. Reminders that come due while this is off are skipped.", kind: true },
  { key: "email_spikes", label: "Complaint spikes", help: "When owners of one of your cars file noticeably more complaints about one system. A rise in reports, not a confirmed defect. Skipped while off.", kind: true },
];

export function EmailPreferencesForm({ initial }: { initial: EmailPreferences }) {
  const id = useId();
  const [prefs, setPrefs] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  async function toggle(key: Key) {
    const value = !prefs[key];
    setPrefs((p) => ({ ...p, [key]: value }));
    setError(null);
    setSaved(false);
    try {
      const fresh = await apiSend<EmailPreferences>("PATCH", "auth/me/email-preferences", { [key]: value });
      setPrefs(fresh);
      setSaved(true);
    } catch (err) {
      setPrefs((p) => ({ ...p, [key]: !value }));
      setError(err instanceof ApiError ? err.detail : "Could not save that change. Try again.");
    }
  }

  return (
    <div>
      <ul className="divide-y divide-line rounded-xl border border-line bg-card">
        {ROWS.map((row) => {
          const disabled = row.kind && !prefs.emails_enabled;
          const on = prefs[row.key];
          return (
            <li key={row.key} className="flex items-start justify-between gap-4 p-4">
              <div>
                <label htmlFor={`${id}-${row.key}`} className="font-semibold">{row.label}</label>
                <p id={`${id}-${row.key}-h`} className="mt-1 text-sm text-muted">{row.help}</p>
              </div>
              <button
                id={`${id}-${row.key}`}
                role="switch"
                aria-checked={on}
                aria-describedby={`${id}-${row.key}-h`}
                disabled={disabled}
                onClick={() => toggle(row.key)}
                className={`relative mt-1 h-7 w-12 shrink-0 rounded-full transition-colors disabled:opacity-40 ${on ? "bg-accent" : "bg-control"}`}
              >
                <span className={`absolute left-0.5 top-0.5 h-6 w-6 rounded-full bg-white shadow transition-transform ${on ? "translate-x-5" : ""}`} />
                <span className="sr-only">{on ? "On" : "Off"}</span>
              </button>
            </li>
          );
        })}
      </ul>
      <div aria-live="polite" className="mt-3 min-h-6 text-sm">
        {error ? <p role="alert" className="font-medium text-danger-soft-ink">{error}</p> : saved ? <p className="text-muted">Saved.</p> : null}
      </div>
    </div>
  );
}
