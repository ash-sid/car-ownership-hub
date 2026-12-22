import Link from "next/link";
import { ApiError } from "@/lib/api";

export function describeError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 429) {
      return err.retryAfter
        ? `Too many requests. Try again in ${err.retryAfter} seconds.`
        : "Too many requests. Wait a moment and try again.";
    }
    if (err.status === 503) return "The vehicle data service is unavailable right now. Try again shortly.";
    return err.detail;
  }
  return "Something went wrong. Try again.";
}

export function ErrorMessage({ error }: { error: unknown }) {
  return (
    <div role="alert" className="rounded-xl border border-danger-soft-ink bg-danger-soft p-4 text-danger-soft-ink">
      <p className="font-semibold">{describeError(error)}</p>
      <Link href="/" className="mt-2 inline-flex min-h-11 items-center font-semibold underline">
        Back to search
      </Link>
    </div>
  );
}
