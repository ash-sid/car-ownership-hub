"use client";

import { useState } from "react";
import { Notice } from "@/components/Notice";
import { RecallCard } from "@/components/RecallCard";
import { RecallStatus } from "@/components/RecallStatus";
import type { MatchedRecall, RecallNotice } from "@/lib/types";

export function GarageRecalls({ vehicleId, initial, notice }: { vehicleId: number; initial: MatchedRecall[]; notice: RecallNotice }) {
  const [recalls, setRecalls] = useState(initial);
  const [seen, setSeen] = useState(initial);
  if (initial !== seen) {
    // The server sent fresh data (after a refresh or coming back to the page): use it.
    setSeen(initial);
    setRecalls(initial);
  }
  const open = recalls.filter((r) => r.status === "needs_attention").length;
  return (
    <section aria-labelledby="recalls">
      <h2 id="recalls" className="font-serif text-2xl font-bold">
        {recalls.length === 0 ? "No recalls listed" : `${open} of ${recalls.length} ${recalls.length === 1 ? "recall needs" : "recalls need"} attention`}
      </h2>
      <div className="mt-4 space-y-3">
        {recalls.map((r) => (
          <div key={r.id}>
            <RecallCard recall={r} />
            {r.also_published_as.length > 0 && (
              <p className="mt-1 px-1 text-sm text-muted">
                Also published as {r.also_published_as.map((a) => `${a.source === "NHTSA" ? "NHTSA" : "Transport Canada"} ${a.campaign_number}`).join(", ")}.
              </p>
            )}
            <RecallStatus vehicleId={vehicleId} recall={r} onChange={(next) => setRecalls((rs) => rs.map((x) => (x.id === next.id ? next : x)))} />
          </div>
        ))}
        <Notice notice={notice} />
      </div>
    </section>
  );
}
