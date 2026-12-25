import { DeleteButton } from "./FormBits";
import { OdometerForm } from "./OdometerForm";
import { formatDate, formatKm } from "@/lib/maintenance";
import type { OdometerReading } from "@/lib/types";

export function OdometerTab({ vehicleId, readings }: { vehicleId: number; readings: OdometerReading[] }) {
  return (
    <div className="space-y-8">
      <OdometerForm vehicleId={vehicleId} />
      <section aria-labelledby="readings">
        <h2 id="readings" className="font-serif text-2xl font-bold">Readings</h2>
        <p className="mt-1 text-sm text-muted">A new reading has to sit between the ones around it. Typed one wrong? Delete it and add it again. We use these to estimate when services are due.</p>
        {readings.length === 0 ? (
          <p className="mt-3 text-muted">No readings yet.</p>
        ) : (
          <ul className="mt-4 divide-y divide-line rounded-xl border border-line bg-card">
            {readings.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 p-4">
                <span className="font-semibold">{formatKm(r.km)}</span>
                <span className="text-muted">{formatDate(r.read_on)}</span>
                <DeleteButton path={`garage/vehicles/${vehicleId}/odometer/${r.id}`} label="Delete reading" />
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
