import { cookies } from "next/headers";
import { TOKEN_COOKIE } from "@/lib/config";
import { forwardToApi } from "@/lib/proxy";

async function handle(request: Request, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const jar = await cookies();
  const { response, clearCookie } = await forwardToApi(request, path, jar.get(TOKEN_COOKIE)?.value);
  if (clearCookie) jar.delete(TOKEN_COOKIE);
  return response;
}

export { handle as GET, handle as POST, handle as PATCH, handle as PUT, handle as DELETE };
