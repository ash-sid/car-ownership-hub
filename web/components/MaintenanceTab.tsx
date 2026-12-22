import { DeleteButton } from "./FormBits";
import { IntervalForm } from "./IntervalForm";
import { ServiceLogForm } from "./ServiceLogForm";
import { dueText, formatDate, formatKm, serviceName, statusBadge, type Tone } from "@/lib/maintenance";
import type { Maintenance, ServiceLog, ServiceType } from "@/lib/types";

const TONES: Record<Tone, string> = {
  ok: "bg-ok-soft text-ok-soft-ink",
  warn: "bg-accent-soft text-accent-soft-ink",
  danger: "bg-danger-soft text-danger-soft-ink",
  neutral: "bg-line text-ink",
};

export function MaintenanceTab({ vehicleId, status, logs, types }: { vehicleId: number; status: Maintenance; logs: ServiceLog[]; types: ServiceType[] }) {
  return (
    <div className="space-y-8">
      <section aria-labelledby="due">
        <h2 id="due" className="font-serif text-2xl font-bold">What is due</h2>
        {status.estimated_km && (
          <p className="mt-1 text-sm text-muted">
            Estimated odometer today: {formatKm(status.estimated_km.km)}
            {status.estimated_km.km_per_day ? ` (about ${Math.round(status.estimated_km.km_per_day)} km a day)` : ""}.
          </p>
        )}
        {status.intervals.length === 0 ? (
          <p className="mt-3 text-muted">Nothing tracked yet. Add a service below to get reminders.</p>
        ) : (
          <ul className="mt-4 space-y-3">
            {status.intervals.map((i) => {
              const badge = statusBadge(i.status);
              return (
                <li key={i.id} className="rounded-xl border border-line bg-card p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-semibold">{serviceName(i.service_type, i.label, types)}</p>
                    <span className={`rounded-full px-2.5 py-0.5 text-sm font-semibold ${TONES[badge.tone]}`}>{badge.label}</span>
                  </div>
                  <p className="mt-1 text-sm">{dueText(i)}</p>
                  <p className="text-sm text-muted">
                    Every {[i.every_km ? formatKm(i.every_km) : null, i.every_months ? `${i.every_months} months` : null].filter(Boolean).join(" or ")}
                    {i.last_done_on ? `. Last done ${formatDate(i.last_done_on)}${i.last_done_km !== null ? ` at ${formatKm(i.last_done_km)}` : ""}.` : "."}
                  </p>
                  <DeleteButton path={`garage/vehicles/${vehicleId}/intervals/${i.id}`} label="Stop tracking" />
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <IntervalForm vehicleId={vehicleId} types={types} />
        <ServiceLogForm vehicleId={vehicleId} types={types} />
      </div>

      <section aria-labelledby="history">
        <h2 id="history" className="font-serif text-2xl font-bold">Service history</h2>
        {logs.length === 0 ? (
          <p className="mt-3 text-muted">No services logged yet.</p>
        ) : (
          <ul className="mt-4 divide-y divide-line rounded-xl border border-line bg-card">
            {logs.map((l) => (
              <li key={l.id} className="flex flex-wrap items-center justify-between gap-2 p-4">
                <div>
                  <p className="font-semibold">{serviceName(l.service_type, l.label, types)}</p>
                  <p className="text-sm text-muted">{formatDate(l.serviced_on)}{l.km !== null ? `, ${formatKm(l.km)}` : ""}{l.notes ? `. ${l.notes}` : ""}</p>
                </div>
                <DeleteButton path={`garage/vehicles/${vehicleId}/services/${l.id}`} label="Delete" />
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
