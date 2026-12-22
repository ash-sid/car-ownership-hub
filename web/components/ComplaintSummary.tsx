import type { ComplaintSummary as Summary } from "@/lib/types";

const fmt = (n: number) => n.toLocaleString("en-US");

export function ComplaintSummary({ data }: { data: Summary }) {
  if (data.total === 0) {
    return <p className="text-muted">No owner complaints on file for this model year.</p>;
  }
  const stats: [string, number][] = [
    ["Complaints", data.total],
    ["Crashes", data.crashes],
    ["Fires", data.fires],
    ["Injuries", data.injuries],
    ["Deaths", data.deaths],
  ];
  const max = Math.max(...data.top_components.map((c) => c.count), 1);
  return (
    <div>
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {stats.map(([label, n]) => (
          <div key={label} className="rounded-xl border border-line bg-card p-3">
            <dt className="text-sm text-muted">{label}</dt>
            <dd className="font-serif text-2xl font-bold">{fmt(n)}</dd>
          </div>
        ))}
      </dl>
      <h3 className="mt-6 font-semibold">Most complained about</h3>
      <ul className="mt-2 space-y-2">
        {data.top_components.map((c) => (
          <li key={c.component} className="text-sm">
            <div className="flex justify-between gap-4">
              <span>{c.component}</span>
              <span className="text-muted">{fmt(c.count)}</span>
            </div>
            <div className="mt-1 h-2 rounded-full bg-accent-soft" aria-hidden="true">
              <div className="h-2 rounded-full bg-accent" style={{ width: `${(c.count / max) * 100}%` }} />
            </div>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-muted">
        Owners file these with NHTSA and NHTSA does not verify them. A complaint is a report, not a
        confirmed defect. US vehicles only.
      </p>
    </div>
  );
}
