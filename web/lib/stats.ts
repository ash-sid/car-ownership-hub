import "server-only";
import { API_URL } from "./config";

export type SiteStats = { recalls: number; complaints: number };

/** Totals for the home page, or null if the API cannot answer (the page then hides them). */
export async function getSiteStats(): Promise<SiteStats | null> {
  try {
    const res = await fetch(`${API_URL}/stats`, { next: { revalidate: 600 }, signal: AbortSignal.timeout(2000) });
    if (!res.ok) return null;
    const data = (await res.json()) as Partial<SiteStats>;
    if (typeof data.recalls !== "number" || typeof data.complaints !== "number") return null;
    return { recalls: data.recalls, complaints: data.complaints };
  } catch {
    return null;
  }
}

/** 1,234,567 -> "1.2M", 12,480 -> "12,480". */
export function compact(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
  return n.toLocaleString("en-US");
}
