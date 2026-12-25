import { API_URL } from "./config";

/** API areas the browser may reach. `auth/token` is deliberately absent: logging in goes
 * through /api/session so the token never reaches page scripts. */
const ALLOWED = ["auth/register", "auth/me", "garage", "vehicles", "health"];

const CLIENT_ADDRESS_HEADERS = ["cf-connecting-ip", "x-forwarded-for"];
const FORWARD_REQUEST_HEADERS = ["content-type", "accept", ...CLIENT_ADDRESS_HEADERS];
const FORWARD_RESPONSE_HEADERS = ["content-type", "retry-after"];

/** The headers that tell the API which visitor a request is for (its rate limits use them). */
export function clientHeaders(source: Headers): Record<string, string> {
  const out: Record<string, string> = {};
  for (const name of CLIENT_ADDRESS_HEADERS) {
    const value = source.get(name);
    if (value) out[name] = value;
  }
  return out;
}

/** A path segment that could climb out of its prefix once the URL is normalised. Next decodes
 * %2F inside a segment, so "garage/..%2Fauth%2Ftoken" arrives as the segments
 * ["garage", "../auth/token"]; fetch would then resolve the "..". */
function unsafeSegment(segment: string): boolean {
  return segment === "." || segment === ".." || /[\\\u0000-\u001f%]/.test(segment);
}

export function isAllowedPath(path: string): boolean {
  if (path.split("/").some((segment) => segment === "" || unsafeSegment(segment))) return false;
  return ALLOWED.some((prefix) => path === prefix || path.startsWith(`${prefix}/`));
}

export interface ProxyResult {
  response: Response;
  /** The API rejected the token: the caller should delete the cookie. */
  clearCookie: boolean;
}

/** Forward one request to the API, adding the bearer token when there is one. */
export async function forwardToApi(
  request: Request,
  segments: string[],
  token: string | undefined,
  fetchFn: typeof fetch = fetch,
): Promise<ProxyResult> {
  const path = segments.join("/");
  if (segments.some((segment) => segment.includes("/") || unsafeSegment(segment)) || !isAllowedPath(path)) {
    return { response: Response.json({ detail: "Not found." }, { status: 404 }), clearCookie: false };
  }
  const search = new URL(request.url).search;
  const headers = new Headers();
  for (const name of FORWARD_REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  if (token) headers.set("authorization", `Bearer ${token}`);

  const hasBody = !["GET", "HEAD"].includes(request.method);
  let upstream: Response;
  try {
    upstream = await fetchFn(`${API_URL}/${path}${search}`, {
      method: request.method,
      headers,
      body: hasBody ? await request.text() : undefined,
      cache: "no-store",
    });
  } catch {
    return {
      response: Response.json({ detail: "The service is unavailable. Try again shortly." }, { status: 503 }),
      clearCookie: false,
    };
  }

  const out = new Headers();
  for (const [name, value] of upstream.headers) {
    if (FORWARD_RESPONSE_HEADERS.includes(name) || name.startsWith("x-ratelimit-")) out.set(name, value);
  }
  const response = new Response(upstream.status === 204 ? null : await upstream.arrayBuffer(), {
    status: upstream.status,
    headers: out,
  });
  return { response, clearCookie: upstream.status === 401 && Boolean(token) };
}
