import { cookies } from "next/headers";
import Link from "next/link";
import { TOKEN_COOKIE } from "@/lib/config";
import { SaveButton } from "@/components/SaveButton";
import { ApiError } from "@/lib/api";
import { serverApi } from "@/lib/server-api";
import { normalizeVin } from "@/lib/vin";
import type { VehicleLookup, VinRecalls } from "@/lib/types";
import { ComplaintSummary } from "@/components/ComplaintSummary";
import { ErrorMessage } from "@/components/ErrorMessage";
import { FreeRepairs } from "@/components/FreeRepairs";
import { OtherBulletins } from "@/components/OtherBulletins";
import { Notice } from "@/components/Notice";
import { RecallCard } from "@/components/RecallCard";
import { SpikeList } from "@/components/SpikeList";

type Params = Promise<Record<string, string | string[] | undefined>>;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";

export const metadata = { title: "Check a car | Car Ownership Hub" };

type View =
  | { error: unknown }
  | {
      name: string;
      sub?: string;
      recalls: VehicleLookup["recalls"];
      lookup: VehicleLookup;
      notice?: VinRecalls["notice"];
      warnings: string[];
      save: Record<string, string | number>;
    };

async function load(q: Awaited<Params>): Promise<View> {
  const vinInput = one(q.vin);
  const make = one(q.make).trim();
  const model = one(q.model).trim();
  const year = Number(one(q.year));
  try {
    if (vinInput) {
      const parsed = normalizeVin(vinInput);
      if ("error" in parsed) return { error: new ApiError(422, parsed.error) };
      const data = await serverApi<VinRecalls>(`vehicles/vin/${parsed.vin}/recalls`);
      const v = data.vehicle;
      const lookup = await serverApi<VehicleLookup>(
        `vehicles/lookup?${new URLSearchParams({ make: v.make, model: v.model, year: String(v.model_year) })}`,
      );
      return {
        name: `${v.model_year} ${v.make} ${v.model}`,
        sub: `VIN ${v.vin}`,
        recalls: data.recalls,
        lookup,
        notice: data.notice,
        warnings: [...(v.check_digit_valid ? [] : ["This VIN's check digit doesn't match. Check it for typos."]), ...v.warnings],
        save: { vin: v.vin },
      };
    }
    if (make && model && Number.isInteger(year) && year > 1900) {
      const lookup = await serverApi<VehicleLookup>(
        `vehicles/lookup?${new URLSearchParams({ make, model, year: String(year) })}`,
      );
      return {
        name: `${year} ${lookup.vehicle.make} ${lookup.vehicle.model}`,
        recalls: lookup.recalls,
        lookup,
        notice: lookup.notice,
        warnings: [],
        save: { make, model, year },
      };
    }
    return { error: new ApiError(422, "Enter a VIN, or a make, model and year.") };
  } catch (error) {
    return { error };
  }
}

export default async function Check({ searchParams }: { searchParams: Params }) {
  const view = await load(await searchParams);
  const signedIn = (await cookies()).has(TOKEN_COOKIE);
  return (
    <Shell>{"error" in view ? <ErrorMessage error={view.error} /> : <Results {...view} signedIn={signedIn} />}</Shell>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <main className="mx-auto max-w-5xl px-4 py-8 sm:py-12">
      <Link href="/" className="inline-flex min-h-11 items-center text-sm font-semibold text-accent underline">
        Check another car
      </Link>
      {children}
    </main>
  );
}

function Results(props: {
  name: string;
  sub?: string;
  recalls: VehicleLookup["recalls"];
  lookup: VehicleLookup;
  notice?: VinRecalls["notice"];
  warnings: string[];
  save: Record<string, string | number>;
  signedIn: boolean;
}) {
  const { signedIn, name, sub, recalls, lookup, notice, warnings, save } = props;
  const signup = `/signup?${new URLSearchParams({ next: `/check?${new URLSearchParams(Object.entries(save).map(([k, v]) => [k, String(v)]))}`, save: "1" })}`;
  return (
    <div className="mt-2 space-y-10">
      <header>
        <h1 className="font-serif text-3xl font-bold sm:text-4xl">{name}</h1>
        {sub && <p className="text-sm text-muted">{sub}</p>}
        {warnings.map((w) => (
          <p key={w} className="mt-2 text-sm font-medium text-danger-soft-ink">{w}</p>
        ))}
      </header>

      <section aria-labelledby="recalls">
        <h2 id="recalls" className="font-serif text-2xl font-bold">
          {recalls.length === 0 ? "No recalls listed" : `${recalls.length} ${recalls.length === 1 ? "recall" : "recalls"} may apply`}
        </h2>
        <div className="mt-4 space-y-3">
          {recalls.map((r) => <RecallCard key={r.id} recall={r} />)}
          <Notice notice={notice} />
        </div>
      </section>

      <FreeRepairs items={lookup.free_repairs} />

      <section aria-labelledby="complaints">
        <h2 id="complaints" className="mb-4 font-serif text-2xl font-bold">Owner complaints</h2>
        <ComplaintSummary data={lookup.complaints} />
      </section>

      <section aria-labelledby="spikes">
        <h2 id="spikes" className="mb-4 font-serif text-2xl font-bold">Recent jumps in complaints</h2>
        <SpikeList spikes={lookup.complaint_spikes} />
      </section>

      <OtherBulletins data={lookup.other_communications} />

      <section className="rounded-2xl border border-line bg-card p-5">
        <h2 className="font-serif text-xl font-bold">Keep an eye on this car</h2>
        <p className="mt-1 text-muted">
          Save it to your garage and we will email you when a new recall or a spike in complaints
          affects it. You can also track maintenance and get service reminders.
        </p>
{signedIn ? (
          <SaveButton save={save} />
        ) : (
          <Link href={signup}
            className="mt-4 inline-flex min-h-11 items-center rounded-lg bg-accent px-5 font-semibold text-accent-ink hover:opacity-90">
            Create a free account
          </Link>
        )}
      </section>
    </div>
  );
}
