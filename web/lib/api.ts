/** Errors from the API, with what the UI needs to explain them. */
export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: string,
    public retryAfter?: number,
  ) {
    super(detail);
  }
}

function detailOf(body: unknown, fallback: string): string {
  const d = (body as { detail?: unknown } | null)?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d[0] && typeof d[0].msg === "string") return d[0].msg;
  return fallback;
}

/** Call the API through the same-origin proxy (browser side). */
export async function apiSend<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api/${path}`, {
    method,
    headers: body === undefined ? undefined : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 204) return undefined as T;
  const data: unknown = await res.json().catch(() => null);
  if (res.status === 401 && typeof window !== "undefined") {
    // The session ran out while the page was open: sign in again, then come back here.
    const here = window.location.pathname + window.location.search;
    // A full page load is intended: it drops the stale page state along with the session.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.href = `/login?expired=1&next=${encodeURIComponent(here)}`;
  }
  if (!res.ok) {
    const retry = Number(res.headers.get("retry-after"));
    throw new ApiError(res.status, detailOf(data, "Something went wrong."), Number.isFinite(retry) && retry > 0 ? retry : undefined);
  }
  return data as T;
}

export const apiGet = <T>(path: string) => apiSend<T>("GET", path);
