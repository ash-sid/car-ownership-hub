import { API_URL, TOKEN_COOKIE } from "./config";

export interface Credentials {
  email: string;
  password: string;
}

export interface LoginResult {
  ok: boolean;
  status: number;
  detail?: string;
  token?: string;
  expiresAt?: Date;
  headers?: Record<string, string>;
}

/** Exchange credentials for a token at the API (OAuth2 password flow). */
export async function requestToken(
  creds: Credentials,
  forwardHeaders: Record<string, string>,
  fetchFn: typeof fetch = fetch,
): Promise<LoginResult> {
  let res: Response;
  try {
    res = await fetchFn(`${API_URL}/auth/token`, {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded", ...forwardHeaders },
      body: new URLSearchParams({ username: creds.email, password: creds.password }),
      cache: "no-store",
    });
  } catch {
    return { ok: false, status: 503, detail: "The service is unavailable. Try again shortly." };
  }
  if (!res.ok) {
    const retry = res.headers.get("retry-after");
    const body = (await res.json().catch(() => ({}))) as { detail?: string };
    return {
      ok: false,
      status: res.status,
      detail: typeof body.detail === "string" ? body.detail : "Could not sign in.",
      headers: retry ? { "retry-after": retry } : undefined,
    };
  }
  const body = (await res.json()) as { access_token: string; expires_at: string };
  return { ok: true, status: 200, token: body.access_token, expiresAt: new Date(body.expires_at) };
}

export function cookieOptions(secure: boolean, expires?: Date) {
  return { name: TOKEN_COOKIE, httpOnly: true, sameSite: "lax" as const, secure, path: "/", expires };
}

export function isSecureRequest(request: Request): boolean {
  const proto = request.headers.get("x-forwarded-proto") ?? new URL(request.url).protocol.replace(":", "");
  return proto === "https";
}
