import { SearchTabs } from "@/components/SearchTabs";

export default function Home() {
  return (
    <main className="mx-auto max-w-5xl px-4 py-12 sm:py-20">
      <h1 className="max-w-2xl font-serif text-4xl font-bold leading-tight sm:text-5xl">
        Did anyone tell you about that recall?
      </h1>
      <p className="mt-4 max-w-2xl text-lg text-muted">
        Second owners often never get the notice. Check a car in a minute, with no account, using
        recalls from NHTSA and Transport Canada and complaints owners filed with NHTSA.
      </p>
      <div className="mt-8 max-w-3xl rounded-2xl border border-line bg-card p-5 sm:p-6">
        <SearchTabs />
      </div>
      <p className="mt-6 max-w-2xl text-sm text-muted">
        Want an email when a new recall or a spike in complaints affects your car, and reminders for
        oil changes and other services? Create a free account and save it to your garage.
      </p>
    </main>
  );
}
