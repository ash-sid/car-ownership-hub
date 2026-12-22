import { EmailPreferencesForm } from "@/components/EmailPreferencesForm";
import { serverApi } from "@/lib/server-api";
import type { EmailPreferences } from "@/lib/types";

export const metadata = { title: "Settings | Car Ownership Hub" };

export default async function Settings() {
  const prefs = await serverApi<EmailPreferences>("auth/me/email-preferences");
  return (
    <main className="mx-auto max-w-2xl px-4 py-12">
      <h1 className="font-serif text-3xl font-bold">Email settings</h1>
      <p className="mb-6 mt-2 text-muted">Choose which emails you get about the cars in your garage.</p>
      <EmailPreferencesForm initial={prefs} />
    </main>
  );
}
