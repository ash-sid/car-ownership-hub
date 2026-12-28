import type { OtherCommunications } from "@/lib/types";

export function OtherBulletins({ data }: { data: OtherCommunications }) {
  if (data.total === 0) return null;
  return (
    <section aria-label="Other bulletins from the manufacturer">
      <details className="rounded-xl border border-line bg-card p-4">
        <summary className="cursor-pointer font-serif text-xl font-bold">
          Other bulletins from the manufacturer
        </summary>
        <p className="mt-3 text-muted">
          NHTSA lists {data.total} repair {data.total === 1 ? "bulletin" : "bulletins"} the
          manufacturer sent its dealers for this model year. Most describe a dealer repair for one
          fault. The systems they mention most:
        </p>
        <ul className="mt-2 space-y-1 text-sm">
          {data.by_component.map((c) => (
            <li key={c.component} className="flex justify-between gap-4 border-b border-line py-1">
              <span>{c.component}</span>
              <span className="font-semibold">{c.count}</span>
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}
