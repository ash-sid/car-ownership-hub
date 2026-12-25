import { describe, expect, it, vi } from "vitest";
import { forwardToApi, isAllowedPath } from "@/lib/proxy";
import { requestToken } from "@/lib/session";

function fakeFetch(status = 200, headers: Record<string, string> = {}, body: unknown = { ok: true }) {
  return vi.fn<typeof fetch>(async () => Response.json(body, { status, headers }));
}

const get = (path: string, headers: Record<string, string> = {}) =>
  new Request(`http://web.test/api/${path}`, { headers });

describe("forwardToApi", () => {
  it("forwards the client address header", async () => {
    const f = fakeFetch();
    await forwardToApi(get("vehicles/lookup", { "cf-connecting-ip": "203.0.113.9" }), ["vehicles", "lookup"], undefined, f);
    const init = f.mock.calls[0][1]!;
    expect(new Headers(init.headers).get("cf-connecting-ip")).toBe("203.0.113.9");
  });

  it("adds the bearer token from the cookie and keeps the query string", async () => {
    const f = fakeFetch();
    const req = new Request("http://web.test/api/garage/vehicles?x=1");
    await forwardToApi(req, ["garage", "vehicles"], "tok", f);
    expect(String(f.mock.calls[0][0])).toMatch(/\/garage\/vehicles\?x=1$/);
    expect(new Headers(f.mock.calls[0][1]!.headers).get("authorization")).toBe("Bearer tok");
  });

  it("asks the caller to delete the cookie when the API returns 401", async () => {
    const r = await forwardToApi(get("garage/vehicles"), ["garage", "vehicles"], "old", fakeFetch(401));
    expect(r.clearCookie).toBe(true);
    expect(r.response.status).toBe(401);
  });

  it("passes Retry-After and rate limit headers on 429", async () => {
    const f = fakeFetch(429, { "retry-after": "17", "x-ratelimit-limit": "60" });
    const r = await forwardToApi(get("vehicles/lookup"), ["vehicles", "lookup"], undefined, f);
    expect(r.response.status).toBe(429);
    expect(r.response.headers.get("retry-after")).toBe("17");
    expect(r.response.headers.get("x-ratelimit-limit")).toBe("60");
  });

  it("does not proxy auth/token or unknown areas", async () => {
    const f = fakeFetch();
    for (const segs of [["auth", "token"], ["docs"], ["openapi.json"]]) {
      const r = await forwardToApi(get(segs.join("/")), segs, undefined, f);
      expect(r.response.status).toBe(404);
    }
    expect(f).not.toHaveBeenCalled();
    expect(isAllowedPath("garage/vehicles/1")).toBe(true);
    expect(isAllowedPath("garagex")).toBe(false);
  });

  it("returns 503 when the API cannot be reached", async () => {
    const f = vi.fn<typeof fetch>(async () => {
      throw new Error("down");
    });
    const r = await forwardToApi(get("health"), ["health"], undefined, f);
    expect(r.response.status).toBe(503);
  });
});

describe("requestToken", () => {
  it("returns the token and expiry on success", async () => {
    const f = fakeFetch(200, {}, { access_token: "abc", expires_at: "2030-01-01T00:00:00Z" });
    const r = await requestToken({ email: "a@b.c", password: "pw" }, { "cf-connecting-ip": "1.2.3.4" }, f);
    expect(r).toMatchObject({ ok: true, token: "abc" });
    expect(new Headers(f.mock.calls[0][1]!.headers).get("cf-connecting-ip")).toBe("1.2.3.4");
  });

  it("surfaces the API's error and retry hint", async () => {
    const f = fakeFetch(429, { "retry-after": "30" }, { detail: "Too many requests." });
    const r = await requestToken({ email: "a@b.c", password: "pw" }, {}, f);
    expect(r).toMatchObject({ ok: false, status: 429, headers: { "retry-after": "30" } });
  });
});

import { clientHeaders } from "@/lib/proxy";

describe("clientHeaders", () => {
  it("keeps only the visitor's address headers", () => {
    const h = new Headers({ "cf-connecting-ip": "203.0.113.9", "x-forwarded-for": "203.0.113.9", cookie: "secret=1", host: "x" });
    expect(clientHeaders(h)).toEqual({ "cf-connecting-ip": "203.0.113.9", "x-forwarded-for": "203.0.113.9" });
  });
  it("returns nothing when there are none", () => {
    expect(clientHeaders(new Headers())).toEqual({});
  });
});

describe("encoded paths cannot climb out of an allowed area", () => {
  it.each([
    ["health", "../openapi.json"],
    ["garage", "../auth/token"],
    ["garage", ".."],
    ["garage", "."],
    ["garage", "..\\auth"],
    ["garage", "%2e%2e"],
  ])("rejects %s/%s", async (...segments) => {
    const f = fakeFetch();
    const r = await forwardToApi(get(segments.join("/")), segments, "tok", f);
    expect(r.response.status).toBe(404);
    expect(f).not.toHaveBeenCalled();
  });

  it("still forwards ordinary paths", async () => {
    const f = fakeFetch();
    const r = await forwardToApi(get("garage/vehicles/3/recalls"), ["garage", "vehicles", "3", "recalls"], "tok", f);
    expect(r.response.status).toBe(200);
  });
});
