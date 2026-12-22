import Link from "next/link";
import { AddVehicleForm } from "@/components/AddVehicleForm";
import { serverApi } from "@/lib/server-api";
import { vehicleName, type EmailPreferences, type Vehicle } from "@/lib/types";

export const metadata = { title: "Your garage | Car Ownership Hub" };

export default async function Garage() {
  const [cars, prefs] = await Promise.all([
    serverApi<Vehicle[]>("garage/vehicles"),
    serverApi<EmailPreferences>("auth/me/email-preferences"),
  ]);
  return (
    <main className="mx-auto max-w-5xl space-y-8 px-4 py-10">
      <h1 className="font-serif text-3xl font-bold">Your garage</h1>

      {!prefs.emails_enabled && (
        <p className="rounded-xl border border-accent bg-accent-soft p-4 text-accent-soft-ink">
          Emails are switched off, so you will not hear about new recalls or services due.{" "}
          <Link href="/settings" className="font-semibold underline">Change email settings</Link>
        </p>
      )}

      {cars.length === 0 ? (
        <p className="text-muted">No cars yet. Add one below, or check a car on the home page and save it.</p>
      ) : (
        <ul className="grid gap-4 sm:grid-cols-2">
          {cars.map((c) => (
            <li key={c.id}>
              <Link href={`/garage/${c.id}`} className="block rounded-xl border border-line bg-card p-4 hover:border-accent">
                <p className="font-serif text-xl font-bold">{c.nickname ?? vehicleName(c)}</p>
                {c.nickname && <p className="text-sm text-muted">{vehicleName(c)}</p>}
                <p className="mt-3">
                  {c.recalls_needing_attention > 0 ? (
                    <span className="rounded-full bg-danger-soft px-2.5 py-0.5 text-sm font-semibold text-danger-soft-ink">
                      {c.recalls_needing_attention} {c.recalls_needing_attention === 1 ? "recall needs" : "recalls need"} attention
                    </span>
                  ) : (
                    <span className="rounded-full bg-ok-soft px-2.5 py-0.5 text-sm font-semibold text-ok-soft-ink">
                      {c.recall_count === 0 ? "No recalls listed" : "All recalls handled"}
                    </span>
                  )}
                </p>
              </Link>
            </li>
          ))}
        </ul>
      )}

      <AddVehicleForm />
    </main>
  );
}
