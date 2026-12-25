import type { IntervalState, IntervalStatus, ServiceType } from "./types";

export type Tone = "ok" | "warn" | "danger" | "neutral";

export function statusBadge(status: IntervalStatus): { label: string; tone: Tone } {
  switch (status) {
    case "ok":
      return { label: "On track", tone: "ok" };
    case "due_soon":
      return { label: "Due soon", tone: "warn" };
    case "overdue":
      return { label: "Overdue", tone: "danger" };
    case "no_history":
      return { label: "Not logged yet", tone: "neutral" };
    case "needs_km":
      return { label: "Needs an odometer reading", tone: "neutral" };
  }
}

export const formatDate = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

export const formatKm = (km: number) => `${km.toLocaleString("en-US")} km`;

export function dueText(s: Pick<IntervalState, "due_on" | "due_km" | "status">): string {
  if (s.status === "needs_km") return "Add an odometer reading from around the last service so the km limit can be counted";
  const parts = [];
  if (s.due_on) parts.push(formatDate(s.due_on));
  if (s.due_km !== null) parts.push(`at ${s.due_km.toLocaleString("en-US")} km`);
  if (parts.length === 0) return "Log it once to start the countdown";
  return `Due ${parts.join(" or ")}`;
}

export function serviceName(type: string, label: string | null, types: ServiceType[]): string {
  return label ?? types.find((t) => t.value === type)?.label ?? type;
}
