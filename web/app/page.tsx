import Link from "next/link";
import { CarOutline } from "@/components/CarOutline";
import { SearchTabs } from "@/components/SearchTabs";
import { compact, getSiteStats } from "@/lib/stats";

const card = "lift rounded-2xl border border-line bg-card p-6";

export default async function Home() {
  const stats = await getSiteStats();
  return (
    <main>
      <section className="relative overflow-hidden bg-night pb-24 text-night-ink">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(900px_400px_at_75%_0%,#4a2410,transparent_60%)]"
        />
        <CarOutline className="pointer-events-none absolute right-4 top-6 hidden w-[22rem] text-accent-glow-ink lg:block xl:right-[max(1rem,calc(50%-34rem))]" />
        <div className="relative mx-auto max-w-5xl px-4 pt-12 sm:pt-20">
          <h1 className="rise max-w-2xl font-serif text-4xl font-bold leading-[1.08] sm:text-6xl">
            Did anyone tell you about that <span className="text-accent-glow-ink">recall?</span>
          </h1>
          <p className="rise mt-5 max-w-xl text-lg text-night-muted [animation-delay:120ms]">
            Second owners often never get the notice. Check a car in a minute, with no account, using
            recalls from NHTSA and Transport Canada and complaints owners filed with NHTSA.
          </p>
          <div className="rise mt-8 max-w-3xl rounded-2xl border border-night-line bg-night-raised p-4 shadow-2xl shadow-black/40 sm:p-5 [animation-delay:240ms]">
            <SearchTabs dark />
          </div>
        </div>
      </section>

      {stats && (
        <section aria-label="What is loaded" className="relative mx-auto -mt-12 max-w-5xl px-4">
          <dl className="grid gap-3 sm:grid-cols-3">
            {[
              [compact(stats.recalls), "recalls tracked"],
              [compact(stats.complaints), "owner complaints loaded"],
              ["US and Canada", "recall sources"],
            ].map(([value, label]) => (
              <div key={label} className="flex flex-col-reverse rounded-2xl border border-line bg-card px-5 py-4 shadow-lg shadow-black/10">
                <dt className="text-sm text-muted">{label}</dt>
                <dd className="font-serif text-3xl font-bold">{value}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}

      <section className="mx-auto max-w-5xl px-4 py-16">
        <h2 className="font-serif text-3xl font-bold">What you get</h2>
        <div className="mt-6 grid gap-3.5 md:grid-cols-6">
          <div className="lift rounded-2xl border border-night bg-night p-6 text-night-ink md:col-span-4">
            <h3 className="text-xl font-semibold">Recalls in plain English</h3>
            <p className="mt-1 text-night-muted">Open recalls for your exact car, with the fix and the official link.</p>
            <ul className="mt-4 text-sm text-night-muted">
              <li className="flex items-center justify-between border-t border-night-line py-2.5">
                Front airbag inflator
                <span className="rounded-full bg-[#4c1616] px-2.5 py-0.5 text-xs font-bold text-night-error">Open</span>
              </li>
              <li className="flex items-center justify-between border-t border-night-line py-2.5">
                Fuel pump relay
                <span className="rounded-full bg-[#12341f] px-2.5 py-0.5 text-xs font-bold text-[#86efac]">Fixed</span>
              </li>
            </ul>
            <p className="mt-2 text-xs text-night-muted">An example, not a real car.</p>
          </div>
          <div className={`${card} md:col-span-2`}>
            <h3 className="text-lg font-semibold">Complaint spikes</h3>
            <p className="mt-1 text-muted">See when owners suddenly start reporting the same problem.</p>
          </div>
          <div className={`${card} md:col-span-2`}>
            <h3 className="text-lg font-semibold">Email alerts</h3>
            <p className="mt-1 text-muted">A new recall or spike on your car reaches you first. You pick what to get.</p>
          </div>
          <div className="lift rounded-2xl border border-accent-soft bg-accent-soft p-6 md:col-span-4">
            <h3 className="text-lg font-semibold text-accent-soft-ink">Maintenance reminders</h3>
            <p className="mt-1 text-accent-soft-ink">
              Log an oil change once and get told when the next one is due, by date or by kilometres.
            </p>
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-5xl px-4 pb-16">
        <h2 className="font-serif text-3xl font-bold">How it works</h2>
        <ol className="mt-6 grid gap-6 sm:grid-cols-3">
          {[
            "Enter your VIN, or pick the make, model and year.",
            "See open recalls and what owners report.",
            "Save the car to a free garage to get alerts.",
          ].map((text, i) => (
            <li key={text} className="flex gap-3">
              <span
                aria-hidden="true"
                className="grid size-9 shrink-0 place-items-center rounded-full bg-accent-glow font-bold text-night-deep"
              >
                {i + 1}
              </span>
              <span>{text}</span>
            </li>
          ))}
        </ol>
        <p className="mt-10 text-muted">
          Want the emails and reminders?{" "}
          <Link href="/signup" className="font-semibold text-accent underline underline-offset-2">
            Create a free account
          </Link>{" "}
          and save your car to your garage.
        </p>
      </section>
    </main>
  );
}
