import { AuthForm } from "@/components/AuthForm";

type Params = Promise<Record<string, string | string[] | undefined>>;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? null;

export const metadata = { title: "Sign in | Car Ownership Hub" };

export default async function Page({ searchParams }: { searchParams: Params }) {
  const q = await searchParams;
  return (
    <main className="mx-auto max-w-md px-4 py-12">
      <h1 className="font-serif text-3xl font-bold">Sign in</h1>
      <p className="mb-6 mt-2 text-muted">
        {one(q.expired) ? "Your session ended. Sign in again to carry on." : "Welcome back."}
      </p>
      <AuthForm mode="login" next={one(q.next)} save={one(q.save) === "1"} />
    </main>
  );
}
