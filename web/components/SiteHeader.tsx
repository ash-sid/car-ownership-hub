import { cookies } from "next/headers";
import Link from "next/link";
import { TOKEN_COOKIE } from "@/lib/config";
import { SignOutButton } from "./SignOutButton";

const link = "inline-flex min-h-11 items-center whitespace-nowrap px-2 text-sm font-medium text-muted hover:text-ink";

export async function SiteHeader() {
  const signedIn = (await cookies()).has(TOKEN_COOKIE);
  return (
    <header className="border-b border-line">
      <nav aria-label="Main" className="mx-auto flex max-w-5xl items-center justify-between px-4 py-2">
        <Link href="/" className="inline-flex min-h-11 items-center font-semibold">
          Car Ownership Hub
        </Link>
        <div className="flex items-center gap-1">
          <Link href="/" className={`${link} hidden sm:inline-flex`}>
            Check a car
          </Link>
          {signedIn ? (
            <>
              <Link href="/garage" className={link}>
                Garage
              </Link>
              <Link href="/settings" className={link}>
                Settings
              </Link>
              <SignOutButton />
            </>
          ) : (
            <>
              <Link href="/login" className={link}>
                Sign in
              </Link>
              <Link
                href="/signup"
                className="inline-flex min-h-11 items-center whitespace-nowrap rounded-lg bg-accent px-4 text-sm font-semibold text-accent-ink hover:opacity-90"
              >
                Create account
              </Link>
            </>
          )}
        </div>
      </nav>
    </header>
  );
}
