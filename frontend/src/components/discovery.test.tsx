import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import JobPage from "@/app/(app)/jobs/[id]/page";
import JobsPage from "@/app/(app)/jobs/page";
import SourcesPage from "@/app/(app)/sources/page";
import type { JobDetail, ProviderAdmin } from "@/lib/types";
import { employerJob, job, mockApi, realJob, renderWithQuery, statistics } from "@/test/utils";

import { AppShell } from "./app-shell";
import { JobCard } from "./job-card";

const navigation = vi.hoisted(() => ({ search: "", replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: navigation.replace, push: vi.fn(), back: vi.fn() }),
  usePathname: () => "/jobs",
  useParams: () => ({ id: "8" }),
  useSearchParams: () => new URLSearchParams(navigation.search),
}));

const facets = { categories: ["Analytics"], locations: [], countries: ["India"], cities: ["Pune"], states: ["Maharashtra"], sources: ["Himalayas"] };
const found = (items: unknown[], total = items.length) => ({ body: { items, total, page: 1, page_size: 12 } });
const guest = () => ({ status: 401, body: { detail: "Log in", code: "unauthorized" } });
const user = { id: 1, name: "A", email: "a@example.com", is_admin: false, email_verified: true, has_password: true, google_connected: false, created_at: "2026-01-01T00:00:00Z" };
const base = {
  "GET /api/auth/me": () => ({ body: user }),
  "GET /api/auth/options": () => ({ body: { google: true, google_setup_hint: false, email: true } }),
  "GET /api/jobs/facets": () => ({ body: facets }),
  "GET /api/jobs/statistics": () => ({ body: statistics }),
  "GET /api/jobs/sync/status": () => ({ body: { running: false, last_success_at: null, active_jobs: 1, sources: [] } }),
};

beforeEach(() => {
  navigation.search = "";
  navigation.replace.mockClear();
});

describe("JobCard", () => {
  it("shows source, dates and the unchanged application link of a real job", () => {
    renderWithQuery(<JobCard job={realJob} />);
    expect(screen.getByText("Job board")).toBeInTheDocument();
    expect(screen.getByText("Open worldwide")).toBeInTheDocument();
    expect(screen.getByText(/^Verified/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Himalayas/ })).toHaveAttribute("href", realJob.source_url);
    const apply = screen.getByRole("link", { name: "Apply for Data Analyst at Northwind Labs, on Himalayas" });
    expect(apply).toHaveAttribute("href", realJob.original_application_url);
    expect(apply).toHaveTextContent("Apply via job board");
    expect(apply).toHaveAttribute("target", "_blank");
    expect(apply.getAttribute("rel")).toContain("noopener");
  });

  it("does not guess missing values", () => {
    renderWithQuery(<JobCard job={{ ...realJob, location: null, remote_status: null, experience_level: null, employment_type: null }} />);
    expect(screen.getByText("Location not stated")).toBeInTheDocument();
    expect(screen.queryByText("Remote")).not.toBeInTheDocument();
  });

  it("offers no application for closed or unsafe listings", () => {
    renderWithQuery(
      <>
        <JobCard job={job} />
        <JobCard job={{ ...realJob, is_active: false }} />
        <JobCard job={{ ...realJob, original_application_url: "javascript:alert(1)" }} />
      </>,
    );
    expect(screen.queryByRole("link", { name: /^Apply/ })).not.toBeInTheDocument();
  });
});

describe("Find jobs", () => {
  it("lists real jobs and passes filters on", async () => {
    navigation.search = "source=Himalayas&posted_within_days=7&remote_only=true&country=India&page=2";
    const calls = mockApi({ ...base, "GET /api/jobs": () => found([realJob], 25) });
    renderWithQuery(<JobsPage />);
    expect(await screen.findByRole("article")).toBeInTheDocument();
    const query = new URLSearchParams(calls.find((call) => call.url.startsWith("/api/jobs?"))!.url.split("?")[1]);
    expect(Object.fromEntries(query)).toMatchObject({ market: "india", sort: "priority", source: "Himalayas", posted_within_days: "7", remote_only: "true", country: "India", page: "2" });
    expect(screen.getByRole("navigation", { name: "Pagination" })).toBeInTheDocument();
  });

  it("says when there are no jobs yet", async () => {
    mockApi({
      ...base,
      "GET /api/auth/me": guest,
      "GET /api/jobs/facets": () => ({ body: { categories: [], locations: [], countries: [], cities: [], states: [], sources: [] } }),
      "GET /api/jobs": () => found([]),
    });
    renderWithQuery(<JobsPage />);
    expect(await screen.findByText(/The job catalogue is still empty/)).toBeInTheDocument();
    expect(screen.queryByRole("article")).not.toBeInTheDocument();
  });

  it("starts with India and can be widened", async () => {
    navigation.search = "market=anywhere&source_type=direct&early_career=true";
    const calls = mockApi({ ...base, "GET /api/jobs": () => found([employerJob]) });
    renderWithQuery(<JobsPage />);
    await screen.findByRole("article");
    const query = new URLSearchParams(calls.find((call) => call.url.startsWith("/api/jobs?"))!.url.split("?")[1]);
    expect(query.has("market")).toBe(false);
    expect(Object.fromEntries(query)).toMatchObject({ source_type: "direct", early_career: "true", sort: "priority" });
    expect(screen.getByRole("button", { name: "Direct employers" })).toHaveAttribute("aria-pressed", "true");
  });

  it("shows errors with a way to retry", async () => {
    mockApi({ ...base, "GET /api/jobs": () => ({ status: 503, body: { detail: "Down for maintenance", code: "x" } }) });
    renderWithQuery(<JobsPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Down for maintenance");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("searches the job boards on request", async () => {
    navigation.search = "q=data+analyst";
    const interpretation = { terms: ["data analyst"], skills: [], relaxation: null };
    const calls = mockApi({
      ...base,
      "POST /api/jobs/search": () => ({ body: { ...found([]).body, interpretation } }),
      "POST /api/jobs/search/live": () => ({ body: { sources: [{ name: "Himalayas", status: "searched", found: 0, new: 0 }], found: 0, new: 0 } }),
    });
    renderWithQuery(<JobsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Search job boards now" }));
    // Empty choices have to be null in the body, which is typed.
    expect(calls.find((call) => call.url === "/api/jobs/search")?.json).toMatchObject({ filters: { market: "india", experience_level: null, remote_scope: null, early_career: false } });
    await waitFor(() => expect(calls.find((call) => call.url === "/api/jobs/search/live")?.json).toEqual({ query: "data analyst" }));
  });
});

describe("AppShell", () => {
  it("lets visitors read jobs and asks only once who they are", async () => {
    const calls = mockApi({ ...base, "GET /api/auth/me": guest, "GET /api/jobs": () => found([realJob]) });
    renderWithQuery(
      <AppShell>
        <JobsPage />
      </AppShell>,
    );
    expect(await screen.findByRole("article")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Log in" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Dashboard" })).not.toBeInTheDocument();
    expect(calls.filter((call) => call.url === "/api/auth/me")).toHaveLength(1);
    expect(navigation.replace).not.toHaveBeenCalled();
  });
});

describe("Unconfirmed email address", () => {
  it("is pointed out without blocking anything", async () => {
    const calls = mockApi({
      ...base,
      "GET /api/auth/me": () => ({ body: { ...user, email_verified: false } }),
      "GET /api/jobs": () => found([realJob]),
      "POST /api/auth/resend-verification": () => ({ status: 202, body: { detail: "Sent.", local_outbox: false } }),
    });
    renderWithQuery(
      <AppShell>
        <JobsPage />
      </AppShell>,
    );
    expect(await screen.findByText(/Please confirm/)).toHaveTextContent("a@example.com");
    expect(await screen.findByRole("article")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Send again" }));
    await waitFor(() => expect(calls.some((call) => call.url === "/api/auth/resend-verification")).toBe(true));
    await userEvent.click(screen.getByRole("button", { name: "Later" }));
    expect(screen.queryByText(/Please confirm/)).not.toBeInTheDocument();
  });
});

it("does not ask to confirm the address if the server cannot send email", async () => {
  const calls = mockApi({
    ...base,
    "GET /api/auth/me": () => ({ body: { ...user, email_verified: false } }),
    "GET /api/auth/options": () => ({ body: { google: true, google_setup_hint: false, email: false } }),
    "GET /api/jobs": () => found([realJob]),
  });
  renderWithQuery(
    <AppShell>
      <JobsPage />
    </AppShell>,
  );
  expect(await screen.findByRole("article")).toBeInTheDocument();
  await waitFor(() => expect(calls.some((call) => call.url === "/api/auth/options")).toBe(true));
  expect(screen.queryByText(/Please confirm/)).not.toBeInTheDocument();
});

describe("Job page", () => {
  const detail: JobDetail = { ...realJob, description: "Build reports.", description_is_excerpt: true, inactive_reason: null, sources: [], education_level: "none", education_requirement: "", is_owner: false };

  it("can be read without an account", async () => {
    mockApi({ "GET /api/auth/me": guest, "GET /api/jobs/8": () => ({ body: detail }) });
    renderWithQuery(<JobPage />);
    expect(await screen.findByText("Build reports.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Log in to compare" })).toHaveAttribute("href", "/login?next=%2Fjobs%2F8");
    expect(screen.getByText(/only provides the beginning/)).toBeInTheDocument();
    expect(screen.getByText("Salary").nextSibling).toHaveTextContent("Not stated");
    expect(screen.getByRole("link", { name: /^Apply/ })).toHaveAttribute("href", detail.original_application_url);
  });

  it("says who published a job and where the application happens", async () => {
    mockApi({ "GET /api/auth/me": guest, "GET /api/jobs/8": () => ({ body: { ...detail, ...employerJob, department: "Insights", link_status: "broken" } }) });
    renderWithQuery(<JobPage />);
    expect(await screen.findByText(/You apply on the employer's own page/)).toHaveTextContent("may ask you to register");
    expect(screen.getByText("Published by").nextSibling).toHaveTextContent("Employer's website");
    expect(screen.getByText("Open to candidates in India").nextSibling).toHaveTextContent("Workplace in India");
    expect(screen.getByText("Department").nextSibling).toHaveTextContent("Insights");
    expect(screen.getByText(/did not work when it was last checked/)).toBeInTheDocument();
  });

  it("does not present unknown eligibility as a yes", async () => {
    mockApi({ "GET /api/auth/me": guest, "GET /api/jobs/8": () => ({ body: { ...detail, remote_scope: "unknown", india_eligible: null } }) });
    renderWithQuery(<JobPage />);
    expect(await screen.findByText(/a third-party job board\./)).toBeInTheDocument();
    expect(screen.getByText("Open to candidates in India").nextSibling).toHaveTextContent("Not stated by the listing");
  });

  it("says when a vacancy is closed", async () => {
    mockApi({ "GET /api/auth/me": guest, "GET /api/jobs/8": () => ({ body: { ...detail, is_active: false, inactive_reason: "expired" } }) });
    renderWithQuery(<JobPage />);
    expect(await screen.findByText(/no longer available/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Apply/ })).not.toBeInTheDocument();
  });
});

describe("Job sources", () => {
  const provider: ProviderAdmin = {
    key: "adzuna", name: "Adzuna", homepage: "https://www.adzuna.com", coverage: "Many countries", source_type: "JOB_AGGREGATOR", status: "awaiting_configuration",
    supports_live_search: true, active_jobs: 0, last_success_at: null, enabled: true, configured: false, missing_settings: ["ADZUNA_APP_ID", "ADZUNA_APP_KEY"],
    documentation: "https://developer.adzuna.com", terms: "https://developer.adzuna.com", sync_interval_hours: 12, running: false, overdue: false,
    next_sync_at: null, consecutive_failures: 0, inactive_jobs: 0, last_run: null,
  }; // prettier-ignore
  const ready: ProviderAdmin = { ...provider, key: "arbeitnow", name: "Arbeitnow", status: "operational", configured: true, missing_settings: [] };

  const board = {
    id: 1, company: "Acme", careers_url: "https://acme.example/careers", ats: "arbeitnow", sector: "", note: "", status: "active", relevant_jobs: 3,
    identifier: "acme", enabled: true, error: null, published_jobs: 40, verified_at: null, last_checked_at: null,
  }; // prettier-ignore

  it("lists employers and switches one off", async () => {
    const calls = mockApi({
      "GET /api/admin/jobs/providers": () => ({ body: [ready] }),
      "GET /api/admin/jobs/sync/logs": () => found([]),
      "GET /api/admin/jobs/companies": () => ({ body: [board, { ...board, id: 2, company: "Tata", ats: null, status: "watchlist" }] }),
      "PUT /api/admin/jobs/companies/1": () => ({ body: { ...board, enabled: false } }),
    });
    renderWithQuery(<SourcesPage />);
    expect(await screen.findByText("Careers page only")).toBeInTheDocument();
    expect(screen.queryByRole("switch", { name: "Read Tata" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("switch", { name: "Read Acme" }));
    await waitFor(() => expect(calls.find((call) => call.method === "PUT")?.json).toEqual({ enabled: false }));
  });

  it("names missing settings and starts a synchronisation", async () => {
    const calls = mockApi({
      "GET /api/admin/jobs/providers": () => ({ body: [provider, ready] }),
      "GET /api/admin/jobs/sync/logs": () => found([]),
      "GET /api/admin/jobs/companies": () => ({ body: [] }),
      "POST /api/admin/jobs/sync": () => ({ status: 202, body: { started: ["arbeitnow"] } }),
      "PUT /api/admin/jobs/providers/arbeitnow": () => ({ body: [provider, { ...ready, enabled: false, status: "disabled" }] }),
    });
    renderWithQuery(<SourcesPage />);
    expect(await screen.findByText("Awaiting configuration")).toBeInTheDocument();
    expect(screen.getByText("ADZUNA_APP_KEY")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Synchronise Adzuna" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Synchronise Arbeitnow" }));
    await waitFor(() => expect(calls.find((call) => call.method === "POST")?.json).toEqual({ provider: "arbeitnow" }));
    await userEvent.click(screen.getByRole("switch", { name: "Use Arbeitnow" }));
    expect(await screen.findByText("Disabled")).toBeInTheDocument();
  });

  it("is closed to other users", async () => {
    mockApi({ "GET /api/admin/jobs/providers": () => ({ status: 403, body: { detail: "No", code: "forbidden" } }) });
    renderWithQuery(<SourcesPage />);
    expect(await screen.findByText("For administrators only")).toBeInTheDocument();
  });
});
