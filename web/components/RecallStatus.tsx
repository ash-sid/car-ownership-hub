"use client";

import { useRouter } from "next/navigation";
import { useId, useState } from "react";
import { ApiError, apiSend } from "@/lib/api";
import type { MatchStatus, MatchedRecall } from "@/lib/types";

const OPTIONS: { value: MatchStatus; label: string }[] = [
  { value: "needs_attention", label: "Needs attention" },
  { value: "fixed", label: "Fixed" },
  { value: "not_applicable", label: "Doesn't apply to my car" },
];

export function RecallStatus({ vehicleId, recall, onChange }: { vehicleId: number; recall: MatchedRecall; onChange: (next: MatchedRecall) => void }) {
  const id = useId();
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState(recall.note ?? "");

  async function save(patch: { status?: MatchStatus; note?: string | null }) {
    const before = recall;
    onChange({ ...recall, ...patch } as MatchedRecall); // optimistic
    setError(null);
    try {
      const fresh = await apiSend<MatchedRecall>("PATCH", `garage/vehicles/${vehicleId}/recalls/${recall.id}`, patch);
      onChange({ ...before, status: fresh.status, note: fresh.note });
      router.refresh(); // so this page and the garage list show the saved state when you come back
    } catch (err) {
      onChange(before); // the typed note stays in the box, so it can be saved again
      setError(err instanceof ApiError ? err.detail : "Could not save that change. Try again.");
    }
  }

  return (
    <div className="mt-3 border-t border-line pt-3">
      <label htmlFor={`${id}-s`} className="text-sm font-medium">Status of this recall on your car</label>
      <select id={`${id}-s`} value={recall.status} onChange={(e) => save({ status: e.target.value as MatchStatus })}
        className="mt-1 block min-h-11 w-full rounded-lg border border-control bg-card px-3 sm:w-72">
        {OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
      <label htmlFor={`${id}-n`} className="mt-3 block text-sm font-medium">Note (optional)</label>
      <input id={`${id}-n`} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)}
        onBlur={() => { if (note !== (recall.note ?? "")) save({ note: note.trim() || null }); }}
        placeholder="Done at the dealer on 3 May" className="mt-1 block min-h-11 w-full rounded-lg border border-control bg-card px-3" />
      {error && <p role="alert" className="mt-2 text-sm font-medium text-danger-soft-ink">{error}</p>}
    </div>
  );
}
