"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError, apiSend } from "@/lib/api";

export function SaveButton({ save }: { save: Record<string, string | number> }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onClick() {
    setBusy(true);
    setError(null);
    try {
      const car = await apiSend<{ id: number }>("POST", "garage/vehicles", save);
      router.push(`/garage/${car.id}`);
    } catch (err) {
      setBusy(false);
      setError(err instanceof ApiError ? err.detail : "Could not save the car. Try again.");
    }
  }

  return (
    <div className="mt-4">
      <button onClick={onClick} disabled={busy}
        className="inline-flex min-h-11 items-center rounded-lg bg-accent px-5 font-semibold text-accent-ink hover:opacity-90 disabled:opacity-60">
        {busy ? "Saving" : "Save to my garage"}
      </button>
      {error && <p role="alert" className="mt-2 text-sm font-medium text-danger-soft-ink">{error}</p>}
    </div>
  );
}
