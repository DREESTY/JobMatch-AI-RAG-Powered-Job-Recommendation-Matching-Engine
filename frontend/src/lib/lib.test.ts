import { describe, expect, it, vi } from "vitest";

import { mockApi } from "@/test/utils";

import { api, ApiError, toQueryString } from "./api";
import { matchLabel, plural, timeAgo, yearsLabel } from "./format";

describe("api", () => {
  it("leaves empty filters out of the query string", () => {
    expect(toQueryString({ title: "C++ dev", company: "", page: 0, remote: false, level: null })).toBe("?title=C%2B%2B+dev&page=0");
    expect(toQueryString({ title: "" })).toBe("");
  });

  it("returns the body, and undefined for 204", async () => {
    mockApi({ "GET /api/jobs": () => ({ body: { total: 3 } }), "DELETE /api/jobs/1": () => ({ status: 204 }) });
    expect(await api("/jobs", { query: { page: 1 } })).toEqual({ total: 3 });
    expect(await api("/jobs/1", { method: "DELETE" })).toBeUndefined();
  });

  it("turns error responses into ApiError with field messages", async () => {
    mockApi({
      "POST /api/x": () => ({
        status: 422,
        body: { detail: "email: invalid", code: "validation_error", errors: [{ field: "email", message: "invalid" }] },
      }),
    });
    const error = await api("/x", { method: "POST", json: {} }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 422, code: "validation_error", fields: { email: "invalid" } });
  });

  it("explains network failures and non-JSON errors", async () => {
    vi.stubGlobal("fetch", async () => new Response("<html>Bad gateway</html>", { status: 502 }));
    await expect(api("/x")).rejects.toMatchObject({ status: 502, message: expect.stringContaining("not responding") });
    vi.stubGlobal("fetch", async () => {
      throw new TypeError("failed");
    });
    await expect(api("/x")).rejects.toMatchObject({ code: "network" });
  });
});

describe("format", () => {
  it("describes years of experience", () => {
    expect(yearsLabel({ min_years: 2, max_years: 5 })).toBe("2–5 years");
    expect(yearsLabel({ min_years: 3, max_years: null })).toBe("3+ years");
    expect(yearsLabel({ min_years: null, max_years: null })).toBeNull();
  });

  it("uses the same score bands as the backend", () => {
    expect([75, 74.9, 60, 45, 44.9].map(matchLabel)).toEqual(["Strong match", "Good match", "Good match", "Partial match", "Weak match"]);
  });

  it("formats counts and relative times", () => {
    expect(plural(1, "job")).toBe("1 job");
    expect(plural(1200, "job")).toBe("1,200 jobs");
    const now = Date.parse("2026-01-01T12:00:00Z");
    expect(timeAgo("2026-01-01T11:59:50Z", now)).toBe("just now");
    expect(timeAgo("2026-01-01T09:00:00Z", now)).toBe("3 h ago");
  });
});
