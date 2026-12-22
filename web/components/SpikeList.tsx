import type { ComplaintSpike } from "@/lib/types";

const month = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-US", { month: "long", year: "numeric", timeZone: "UTC" });

export function SpikeList({ spikes }: { spikes: ComplaintSpike[] }) {
  if (spikes.length === 0) {
    return <p className="text-muted">No unusual jumps in complaints in the last year.</p>;
  }
  return (
    <ul className="space-y-3">
      {spikes.map((s) => (
        <li key={`${s.system}-${s.period}`} className="rounded-xl border border-line bg-card p-4">
          <p className="font-semibold">
            <span className="mr-2 rounded-full bg-accent-soft px-2.5 py-0.5 text-sm text-accent-soft-ink">
              {s.system}
            </span>
            {month(s.period)}
          </p>
          <p className="mt-2 text-sm">
            Owners filed {s.count} complaints that month, against about {s.baseline_mean.toFixed(1)} a
            month before. That is a rise in reports, not a confirmed defect.
          </p>
          {s.note && <p className="mt-1 text-sm text-muted">{s.note}</p>}
        </li>
      ))}
    </ul>
  );
}
