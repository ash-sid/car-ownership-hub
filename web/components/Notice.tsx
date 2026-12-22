import type { RecallNotice } from "@/lib/types";

const FALLBACK: RecallNotice = {
  disclaimer:
    "Public data lists recalls by make, model and year. It can't show whether this car was already repaired, and some recalls cover only part of a model year's production.",
  vin_checks: [
    {
      label: "NHTSA recall check by VIN (United States)",
      url: "https://www.nhtsa.gov/recalls",
      how: "Enter the VIN to see this car's open recalls.",
    },
  ],
};

export function Notice({ notice = FALLBACK }: { notice?: RecallNotice }) {
  return (
    <aside className="rounded-xl border border-accent bg-accent-soft p-4 text-accent-soft-ink" aria-label="What this list can't tell you">
      <p className="font-semibold">Check your exact car</p>
      <p className="mt-1 text-sm">{notice.disclaimer}</p>
      <ul className="mt-2 space-y-1 text-sm">
        {notice.vin_checks.map((c) => (
          <li key={c.label}>
            {c.url ? (
              <a href={c.url} target="_blank" rel="noopener noreferrer" className="font-semibold underline">
                {c.label}
                <span className="sr-only"> (opens in a new tab)</span>
              </a>
            ) : (
              <span className="font-semibold">{c.label}</span>
            )}
            : {c.how}
          </li>
        ))}
      </ul>
    </aside>
  );
}
