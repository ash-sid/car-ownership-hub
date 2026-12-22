"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError, apiSend } from "@/lib/api";

export function DeleteVehicleButton({ id, name }: { id: number; name: string }) {
  const router = useRouter();
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function remove() {
    try {
      await apiSend("DELETE", `garage/vehicles/${id}`);
      router.push("/garage");
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not remove the car. Try again.");
    }
  }

  if (!confirming) {
    return <button onClick={() => setConfirming(true)} className="min-h-11 text-sm font-semibold text-danger-soft-ink underline">Remove this car</button>;
  }
  return (
    <div role="group" aria-label={`Remove ${name}`} className="flex flex-wrap items-center gap-3">
      <span className="text-sm">Remove {name} and its history?</span>
      <button onClick={remove} className="min-h-11 rounded-lg bg-danger-soft-ink px-4 text-sm font-semibold text-white">Yes, remove it</button>
      <button onClick={() => setConfirming(false)} className="min-h-11 rounded-lg border border-line px-4 text-sm font-semibold">Keep it</button>
      {error && <p role="alert" className="w-full text-sm font-medium text-danger-soft-ink">{error}</p>}
    </div>
  );
}
