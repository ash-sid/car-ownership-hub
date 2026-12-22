import { NextResponse, type NextRequest } from "next/server";
import { TOKEN_COOKIE } from "@/lib/config";
import { loginUrl } from "@/lib/redirect";

/** Send visitors without a session to the login page. The API still checks the token. */
export function proxy(request: NextRequest) {
  if (request.cookies.has(TOKEN_COOKIE)) return NextResponse.next();
  const { pathname, search } = request.nextUrl;
  return NextResponse.redirect(new URL(loginUrl(pathname, search), request.url));
}

export const config = { matcher: ["/garage/:path*", "/settings"] };
