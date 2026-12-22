import Link from "next/link";

export const TABS = [
  { id: "recalls", label: "Recalls" },
  { id: "maintenance", label: "Maintenance" },
  { id: "odometer", label: "Odometer" },
  { id: "complaints", label: "Complaints" },
] as const;
export type TabId = (typeof TABS)[number]["id"];

export function CarTabs({ carId, current }: { carId: number; current: TabId }) {
  return (
    <nav aria-label="Car sections" className="flex flex-wrap gap-2 border-b border-line pb-3">
      {TABS.map((t) => (
        <Link key={t.id} href={`/garage/${carId}?tab=${t.id}`} aria-current={t.id === current ? "page" : undefined}
          className={`inline-flex min-h-11 items-center rounded-full px-4 text-sm font-semibold ${t.id === current ? "bg-ink text-paper" : "text-muted hover:text-ink"}`}>
          {t.label}
        </Link>
      ))}
    </nav>
  );
}
