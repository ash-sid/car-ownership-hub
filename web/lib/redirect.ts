/** Only same-site relative paths may be used as a post-login destination. */
export function safeNext(next: string | null | undefined, fallback = "/garage"): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return fallback;
  // URL parsers drop tabs and newlines, so "/<TAB>/evil.example" would become "//evil.example".
  // Resolve it the way a browser would and insist it stays on this site.
  if (/[\u0000-\u001f\u007f]/.test(next)) return fallback;
  const base = "http://site.invalid";
  try {
    const url = new URL(next, base);
    if (url.origin !== base) return fallback;
  } catch {
    return fallback;
  }
  return next;
}

export function loginUrl(pathname: string, search: string): string {
  return `/login?next=${encodeURIComponent(pathname + search)}`;
}
