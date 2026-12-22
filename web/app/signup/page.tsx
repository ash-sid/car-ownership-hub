import { AuthForm } from "@/components/AuthForm";

type Params = Promise<Record<string, string | string[] | undefined>>;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? null;

export const metadata = { title: "Create your account | Car Ownership Hub" };

export default async function Page({ searchParams }: { searchParams: Params }) {
  const q = await searchParams;
  return (
    <main className="mx-auto max-w-md px-4 py-12">
      <h1 className="font-serif text-3xl font-bold">Create your account</h1>
      <p className="mb-6 mt-2 text-muted">Save cars, get emailed about recalls and complaint spikes, and track maintenance. It is free.</p>
      <AuthForm mode="signup" next={one(q.next)} save={one(q.save) === "1"} />
    </main>
  );
}
