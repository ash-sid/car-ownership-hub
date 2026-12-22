import type { Recall } from "@/lib/types";

const SOURCE = { NHTSA: "NHTSA (United States)", TC: "Transport Canada" } as const;

export function RecallCard({ recall }: { recall: Recall }) {
  return (
    <article className="rounded-xl border border-line bg-card p-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="rounded-full bg-danger-soft px-2.5 py-0.5 font-semibold text-danger-soft-ink">
          {recall.component ?? "Recall"}
        </span>
        <span className="text-muted">
          {SOURCE[recall.source]} {recall.campaign_number}
          {recall.recall_date ? `, ${recall.recall_date}` : ""}
        </span>
      </div>
      {recall.summary && <p className="mt-3">{recall.summary}</p>}
      {recall.consequence && (
        <p className="mt-2 text-sm">
          <span className="font-semibold">What can happen: </span>
          {recall.consequence}
        </p>
      )}
      {recall.remedy && (
        <p className="mt-2 text-sm">
          <span className="font-semibold">The fix: </span>
          {recall.remedy}
        </p>
      )}
      <a
        href={recall.official_url}
        target="_blank"
        rel="noopener noreferrer"
        className="mt-3 inline-flex min-h-11 items-center text-sm font-semibold text-accent underline"
      >
        See it on the {recall.source === "NHTSA" ? "NHTSA" : "Transport Canada"} site
        <span className="sr-only"> (opens in a new tab)</span>
      </a>
    </article>
  );
}
