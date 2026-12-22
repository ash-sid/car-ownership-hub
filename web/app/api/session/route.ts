import { cookies } from "next/headers";
import { API_URL, TOKEN_COOKIE } from "@/lib/config";
import { cookieOptions, isSecureRequest, requestToken } from "@/lib/session";

function clientHeaders(request: Request): Record<string, string> {
  const out: Record<string, string> = {};
  for (const name of ["cf-connecting-ip", "x-forwarded-for"]) {
    const value = request.headers.get(name);
    if (value) out[name] = value;
  }
  return out;
}

/** Log in: the token goes into an httpOnly cookie and is never returned. */
export async function POST(request: Request) {
  const body = (await request.json().catch(() => null)) as { email?: string; password?: string } | null;
  if (!body?.email || !body.password) {
    return Response.json({ detail: "Enter your email and password." }, { status: 422 });
  }
  const result = await requestToken({ email: body.email, password: body.password }, clientHeaders(request));
  if (!result.ok) {
    return Response.json({ detail: result.detail }, { status: result.status, headers: result.headers });
  }
  (await cookies()).set({ ...cookieOptions(isSecureRequest(request), result.expiresAt), value: result.token! });
  return Response.json({ email: body.email.toLowerCase() });
}

/** Log out. */
export async function DELETE() {
  (await cookies()).delete(TOKEN_COOKIE);
  return new Response(null, { status: 204 });
}

/** Who is signed in, or 401. */
export async function GET(request: Request) {
  const jar = await cookies();
  const token = jar.get(TOKEN_COOKIE)?.value;
  if (!token) return Response.json({ detail: "Not signed in." }, { status: 401 });
  const res = await fetch(`${API_URL}/auth/me`, {
    headers: { authorization: `Bearer ${token}`, ...clientHeaders(request) },
    cache: "no-store",
  }).catch(() => null);
  if (!res) return Response.json({ detail: "The service is unavailable." }, { status: 503 });
  if (res.status === 401) {
    jar.delete(TOKEN_COOKIE);
    return Response.json({ detail: "Not signed in." }, { status: 401 });
  }
  return Response.json(await res.json(), { status: res.status });
}
