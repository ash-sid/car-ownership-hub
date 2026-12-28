import type { Communication } from "@/lib/types";

const VISIBLE = 5;

function label(item: Communication): string {
  if (item.kind === "campaign") return "Service campaign";
  return item.kind_source === "text" ? "May be a free-repair program" : "Warranty extension";
}

function Program({ item }: { item: Communication }) {
  return (
    <article className="rounded-xl border border-line bg-card p-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="rounded-full bg-accent-soft px-2.5 py-0.5 font-semibold text-accent-soft-ink">
          {label(item)}
        </span>
        <span className="text-muted">
          {item.communicated_on ?? item.added_on}
          {item.document_id ? `, ${item.document_id}` : ""}
        </span>
      </div>
      <p className="mt-3">{item.excerpt}</p>
      <p className="mt-2 text-sm font-semibold">Ask a dealer to check your VIN.</p>
      <p className="text-sm text-muted">Older records often have no PDF. The search link works for those.</p>
      <div className="mt-1 flex flex-wrap gap-x-5">
        <a
          href={item.record_url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex min-h-11 items-center text-sm font-semibold text-accent underline"
        >
          Read NHTSA&apos;s copy (PDF)
          <span className="sr-only"> of {item.document_id || item.nhtsa_id} (opens in a new tab)</span>
        </a>
        <a
          href={item.search_url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex min-h-11 items-center text-sm font-semibold text-accent underline"
        >
          Search NHTSA for this document
          <span className="sr-only"> {item.document_id || item.nhtsa_id} (opens in a new tab)</span>
        </a>
      </div>
    </article>
  );
}

export function FreeRepairs({ items }: { items: Communication[] }) {
  if (items.length === 0) return null;
  const shown = items.slice(0, VISIBLE);
  const rest = items.slice(VISIBLE);
  return (
    <section aria-labelledby="free-repairs">
      <h2 id="free-repairs" className="font-serif text-2xl font-bold">
        Possible free repairs
      </h2>
      <p className="mt-1 text-muted">
        Manufacturers file these with NHTSA. A dealer can tell you whether your car qualifies.
      </p>
      <div className="mt-4 space-y-3">
        {shown.map((item) => (
          <Program key={item.nhtsa_id} item={item} />
        ))}
        {rest.length > 0 && (
          <details className="space-y-3">
            <summary className="inline-flex min-h-11 cursor-pointer items-center text-sm font-semibold text-accent underline">
              Show {rest.length} more
            </summary>
            {rest.map((item) => (
              <Program key={item.nhtsa_id} item={item} />
            ))}
          </details>
        )}
      </div>
    </section>
  );
}
