"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError, apiSend } from "@/lib/api";

export const inputClass = "min-h-11 w-full rounded-lg border border-control bg-card px-3 text-base";
export const primaryButton =
  "inline-flex min-h-11 items-center rounded-lg bg-accent px-5 font-semibold text-accent-ink hover:opacity-90 disabled:opacity-60";

export function Field({ label, htmlFor, children, hint }: { label: string; htmlFor: string; children: React.ReactNode; hint?: string }) {
  return (
    <div>
      <label htmlFor={htmlFor} className="mb-1 block text-sm font-medium">{label}</label>
      {children}
      {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
    </div>
  );
}

export function errorText(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 429) return `Too many requests. Try again in ${err.retryAfter ?? "a few"} seconds.`;
    return err.detail;
  }
  return "Something went wrong. Try again.";
}

/** Submit a JSON body, show the API's error beside the form, refresh the page on success. */
export function useSubmit(method: string, path: string, after?: () => void) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(body: unknown, form?: HTMLFormElement) {
    setBusy(true);
    setError(null);
    try {
      await apiSend(method, path, body);
      form?.reset();
      after?.();
      router.refresh();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return { submit, error, busy };
}

export function DeleteButton({ path, label }: { path: string; label: string }) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  return (
    <>
      <button
        onClick={async () => {
          try {
            await apiSend("DELETE", path);
            router.refresh();
          } catch (err) {
            setError(errorText(err));
          }
        }}
        className="min-h-11 px-2 text-sm font-semibold text-danger-soft-ink underline"
      >
        {label}
      </button>
      {error && <span role="alert" className="text-sm font-medium text-danger-soft-ink">{error}</span>}
    </>
  );
}
