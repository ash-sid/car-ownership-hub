"use client";

import { useRouter } from "next/navigation";

export function SignOutButton() {
  const router = useRouter();
  async function signOut() {
    await fetch("/api/session", { method: "DELETE" });
    router.push("/");
    router.refresh();
  }
  return (
    <button onClick={signOut} className="inline-flex min-h-11 items-center whitespace-nowrap px-2 text-sm font-medium text-night-muted hover:text-night-ink">
      Sign out
    </button>
  );
}
