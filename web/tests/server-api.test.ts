import { beforeEach, describe, expect, it, vi } from "vitest";

const redirect = vi.fn((url: string): never => {
  throw new Error(`REDIRECT ${url}`);
});
let hasToken = true;

vi.mock("server-only", () => ({}));
vi.mock("next/navigation", () => ({ redirect }));
vi.mock("next/headers", () => ({
  cookies: async () => ({ get: () => (hasToken ? { value: "tok" } : undefined) }),
  headers: async () => new Headers(),
}));

beforeEach(() => {
  redirect.mockClear();
  hasToken = true;
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({ detail: "Invalid token" }, { status: 401 })));
});

describe("serverApi", () => {
  it("sends a rejected session to the login page", async () => {
    const { serverApi } = await import("@/lib/server-api");
    await expect(serverApi("garage/vehicles")).rejects.toThrow("REDIRECT /login?expired=1");
  });

  it("does not redirect a signed-out visitor's 401", async () => {
    hasToken = false;
    const { serverApi } = await import("@/lib/server-api");
    await expect(serverApi("garage/vehicles")).rejects.toMatchObject({ status: 401 });
    expect(redirect).not.toHaveBeenCalled();
  });
});
