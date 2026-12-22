import { serverApi } from "@/lib/server-api";

export const metadata = { title: "Your garage | Car Ownership Hub" };

export default async function Garage() {
  const me = await serverApi<{ email: string }>("auth/me");
  return (
    <main className="mx-auto max-w-5xl px-4 py-12">
      <h1 className="font-serif text-3xl font-bold">Your garage</h1>
      <p className="mt-2 text-muted">Signed in as {me.email}.</p>
    </main>
  );
}
