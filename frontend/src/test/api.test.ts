import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, buildUrl, getJson } from "@/services/api";

afterEach(() => vi.unstubAllGlobals());

describe("api client", () => {
  it("drops empty params when building URLs", () => {
    expect(buildUrl("/api/x", { a: 1, b: null, c: "", d: undefined, e: false })).toBe("/api/x?a=1&e=false");
  });

  it("returns parsed JSON on success", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ status: "ok" }), { status: 200 })));
    await expect(api.health()).resolves.toMatchObject({ status: "ok" });
  });

  it("surfaces FastAPI detail messages as ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "⚠ Population denominator unavailable. Rate calculation disabled." }), { status: 422 })));
    const err = await getJson("/api/crimes/choropleth").catch((e: ApiError) => e) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(422);
    expect(err.message).toContain("Population denominator unavailable");
  });

  it("reports an unreachable backend clearly", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    const err = await getJson("/api/health").catch((e: ApiError) => e) as ApiError;
    expect(err.status).toBe(0);
    expect(err.message).toMatch(/Cannot reach/);
  });

  it("joins validation error arrays", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: [{ msg: "bad year" }, { msg: "bad metric" }] }), { status: 422 })));
    const err = await getJson("/api/x").catch((e: ApiError) => e) as ApiError;
    expect(err.message).toBe("bad year; bad metric");
  });
});
