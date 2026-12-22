import "server-only";
import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";
import { ApiError } from "./api";
import { API_URL, TOKEN_COOKIE } from "./config";
import { clientHeaders } from "./proxy";

/** Call the API from a server component, as the signed-in user if there is one. */
export async function serverApi<T>(path: string, extra: Record<string, string> = {}): Promise<T> {
  const token = (await cookies()).get(TOKEN_COOKIE)?.value;
  let res: Response;
  try {
    res = await fetch(`${API_URL}/${path}`, {
      headers: { ...extra, ...clientHeaders(await headers()), ...(token ? { authorization: `Bearer ${token}` } : {}) },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(503, "The service is unavailable. Try again shortly.");
  }
  // The API no longer accepts this login (expired, or the server secret changed):
  // start over at the login page instead of showing an error.
  if (res.status === 401 && token) redirect("/login?expired=1");
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const retry = Number(res.headers.get("retry-after"));
    const d = (data as { detail?: unknown } | null)?.detail;
    throw new ApiError(res.status, typeof d === "string" ? d : "Something went wrong.", retry > 0 ? retry : undefined);
  }
  return data as T;
}
