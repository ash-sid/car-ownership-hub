"use client";

import Link from "next/link";

// Shown when a page can't load its data, for instance while the API is rate limiting or
// down. (Next hides the original error from the browser, so this stays general.)
export default function ErrorPage({ reset }: { error: Error; reset: () => void }) {
  return (
    <main className="mx-auto max-w-2xl px-4 py-16">
      <h1 className="font-serif text-3xl font-bold">This page couldn&apos;t load</h1>
      <p className="mt-3">The service may be busy or briefly unavailable. Your saved cars are safe. Try again in a moment.</p>
      <div className="mt-6 flex flex-wrap gap-3">
        <button type="button" onClick={reset} className="inline-flex min-h-11 items-center rounded-lg bg-accent px-5 font-semibold text-accent-ink hover:opacity-90">
          Try again
        </button>
        <Link href="/" className="inline-flex min-h-11 items-center font-semibold underline">
          Back to search
        </Link>
      </div>
    </main>
  );
}
