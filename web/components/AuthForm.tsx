"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState } from "react";
import { ApiError, apiSend } from "@/lib/api";
import { safeNext } from "@/lib/redirect";

interface Props {
  mode: "login" | "signup";
  next: string | null;
  /** Add the car described by `next` (a /check URL) to the garage after signing in. */
  save: boolean;
}

const input = "min-h-11 w-full rounded-lg border border-control bg-card px-3 text-base";

function message(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 429) return err.retryAfter ? `Too many attempts. Try again in ${err.retryAfter} seconds.` : "Too many attempts. Wait a moment and try again.";
    if (err.status === 409) return "An account with this email already exists. Try signing in.";
    if (err.status === 401) return "Wrong email or password.";
    if (err.status === 503) return "The service is unavailable right now. Try again shortly.";
    return err.detail;
  }
  return "Something went wrong. Try again.";
}

export function AuthForm({ mode, next, save }: Props) {
  const router = useRouter();
  const id = useId();
  const [show, setShow] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const signup = mode === "signup";

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const email = String(f.get("email") ?? "").trim();
    const password = String(f.get("password") ?? "");
    setBusy(true);
    setError(null);
    try {
      if (signup) await apiSend("POST", "auth/register", { email, password });
    } catch (err) {
      setBusy(false);
      return setError(message(err));
    }
    try {
      const res = await fetch("/api/session", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ email, password }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { detail?: string };
        const retry = Number(res.headers.get("retry-after")) || undefined;
        throw new ApiError(res.status, body.detail ?? "Could not sign in.", retry);
      }
      let dest = safeNext(next);
      if (save && next?.startsWith("/check?")) {
        const q = new URLSearchParams(next.slice("/check?".length));
        const body = q.get("vin")
          ? { vin: q.get("vin") }
          : { make: q.get("make"), model: q.get("model"), year: Number(q.get("year")) };
        try {
          const car = await apiSend<{ id: number }>("POST", "garage/vehicles", body);
          dest = `/garage/${car.id}`;
        } catch {
          dest = "/garage"; // signed in; adding the car can be retried from the garage
        }
      }
      router.push(dest);
      router.refresh();
    } catch (err) {
      setBusy(false);
      setError(message(err));
    }
  }

  const other = signup ? "/login" : "/signup";
  const otherQuery = next ? `?${new URLSearchParams({ next, ...(save ? { save: "1" } : {}) })}` : "";
  return (
    <form method="post" onSubmit={onSubmit} noValidate className="space-y-4">
      <div>
        <label htmlFor={`${id}-email`} className="mb-1 block text-sm font-medium">Email</label>
        <input id={`${id}-email`} name="email" type="email" autoComplete="email" required className={input}
          aria-describedby={error ? `${id}-err` : undefined} />
      </div>
      <div>
        <label htmlFor={`${id}-pw`} className="mb-1 block text-sm font-medium">Password</label>
        <div className="flex gap-2">
          <input id={`${id}-pw`} name="password" type={show ? "text" : "password"} required minLength={signup ? 8 : undefined}
            autoComplete={signup ? "new-password" : "current-password"} className={input}
            aria-describedby={signup ? `${id}-hint` : undefined} />
          <button type="button" onClick={() => setShow((s) => !s)} aria-pressed={show}
            className="min-h-11 rounded-lg border border-line px-3 text-sm font-medium">
            {show ? "Hide" : "Show"}
          </button>
        </div>
        {signup && <p id={`${id}-hint`} className="mt-1 text-sm text-muted">At least 8 characters. A long phrase works well.</p>}
      </div>
      {error && <p id={`${id}-err`} role="alert" className="text-sm font-medium text-danger-soft-ink">{error}</p>}
      <button type="submit" disabled={busy}
        className="inline-flex min-h-11 w-full items-center justify-center rounded-lg bg-accent px-5 font-semibold text-accent-ink hover:opacity-90 disabled:opacity-60">
        {busy ? "Please wait" : signup ? "Create account" : "Sign in"}
      </button>
      <p className="text-sm text-muted">
        {signup ? "Already have an account? " : "New here? "}
        <Link href={`${other}${otherQuery}`} className="font-semibold text-accent underline">
          {signup ? "Sign in" : "Create an account"}
        </Link>
      </p>
    </form>
  );
}
