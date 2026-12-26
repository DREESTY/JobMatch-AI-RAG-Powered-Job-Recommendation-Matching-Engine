import { describe, expect, it, vi } from "vitest";

import { mockApi } from "@/test/utils";

import { api, ApiError, toQueryString } from "./api";
import { externalUrl, matchLabel, plural, postedLabel, salaryLabel, timeAgo, yearsLabel } from "./format";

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
    expect(timeAgo("2025-12-29T12:00:00Z", now)).toBe("3 days ago");
  });

  it("says what a date means and never invents one", () => {
    const now = Date.parse("2026-01-01T12:00:00Z");
    const dates = { source_published_at: "2026-01-01T09:00:00Z", source_date_is_update: false, first_seen_at: "2026-01-01T11:00:00Z" };
    expect(postedLabel(dates, now)).toBe("Posted 3 h ago");
    expect(postedLabel({ ...dates, source_date_is_update: true }, now)).toBe("Updated 3 h ago");
    expect(postedLabel({ ...dates, source_published_at: null }, now)).toBe("Date not stated, found 1 h ago");
  });

  it("shows the salary only as far as it is stated", () => {
    const none = { salary_min: null, salary_max: null, salary_currency: null, salary_period: null, salary_text: null };
    expect(salaryLabel(none)).toBeNull();
    expect(salaryLabel({ ...none, salary_text: "$20/hour" })).toBe("$20/hour");
    expect(salaryLabel({ ...none, salary_min: 50000, salary_max: 70000, salary_currency: "EUR", salary_period: "year" })).toBe("EUR 50,000–70,000 per year");
    expect(salaryLabel({ ...none, salary_min: 50000, salary_currency: "EUR" })).toBe("EUR from 50,000");
    expect(salaryLabel({ ...none, salary_max: 9, salary_currency: "EUR" })).toBe("EUR up to 9");
  });

  it("only accepts web addresses as links", () => {
    expect(externalUrl("https://example.com/a?b=1")).toBe("https://example.com/a?b=1");
    expect(externalUrl("javascript:alert(1)")).toBeUndefined();
    expect(externalUrl(null)).toBeUndefined();
  });
});
