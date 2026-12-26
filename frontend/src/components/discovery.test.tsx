import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import JobPage from "@/app/(app)/jobs/[id]/page";
import JobsPage from "@/app/(app)/jobs/page";
import SourcesPage from "@/app/(app)/sources/page";
import type { JobDetail, ProviderAdmin } from "@/lib/types";
import { job, mockApi, realJob, renderWithQuery, statistics } from "@/test/utils";

import { AppShell } from "./app-shell";
import { JobCard } from "./job-card";

const navigation = vi.hoisted(() => ({ search: "", replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: navigation.replace, push: vi.fn(), back: vi.fn() }),
  usePathname: () => "/jobs",
  useParams: () => ({ id: "8" }),
  useSearchParams: () => new URLSearchParams(navigation.search),
}));

const facets = { categories: ["Analytics"], locations: [], countries: ["India"], sources: ["Himalayas"] };
const found = (items: unknown[], total = items.length) => ({ body: { items, total, page: 1, page_size: 12 } });
const guest = () => ({ status: 401, body: { detail: "Log in", code: "unauthorized" } });
const user = { id: 1, name: "A", email: "a@example.com", is_admin: false, created_at: "2026-01-01T00:00:00Z" };
const base = {
  "GET /api/auth/me": () => ({ body: user }),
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
    expect(screen.getByText("Real job")).toBeInTheDocument();
    expect(screen.queryByText("DEMO")).not.toBeInTheDocument();
    expect(screen.getByText(/^Verified/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Himalayas/ })).toHaveAttribute("href", realJob.source_url);
    const apply = screen.getByRole("link", { name: "Apply for Data Analyst at Northwind Labs on Himalayas" });
    expect(apply).toHaveAttribute("href", realJob.original_application_url);
    expect(apply).toHaveAttribute("target", "_blank");
    expect(apply.getAttribute("rel")).toContain("noopener");
  });

  it("does not guess missing values", () => {
    renderWithQuery(<JobCard job={{ ...realJob, location: null, remote_status: null, experience_level: null, employment_type: null }} />);
    expect(screen.getByText("Location not stated")).toBeInTheDocument();
    expect(screen.queryByText("Remote")).not.toBeInTheDocument();
  });

  it("offers no application for demo, closed or unsafe listings", () => {
    const url = realJob.original_application_url;
    renderWithQuery(
      <>
        <JobCard job={{ ...job, original_application_url: url }} />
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
    expect(Object.fromEntries(query)).toMatchObject({ source: "Himalayas", posted_within_days: "7", remote_only: "true", country: "India", page: "2" });
    expect(query.has("demo")).toBe(false);
    expect(screen.getByRole("navigation", { name: "Pagination" })).toBeInTheDocument();
  });

  it("explains missing real jobs instead of showing demo jobs", async () => {
    mockApi({
      ...base,
      "GET /api/auth/me": guest,
      "GET /api/jobs/facets": () => ({ body: { categories: [], locations: [], countries: [], sources: [] } }),
      "GET /api/jobs": () => found([]),
    });
    renderWithQuery(<JobsPage />);
    expect(
      await screen.findByText("No real jobs have been synchronized yet. Connect a job provider or run a synchronization to discover current opportunities."),
    ).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "View demo data" }));
    expect(navigation.replace.mock.calls[0]?.[0]).toContain("demo=true");
  });

  it("marks demo mode clearly", async () => {
    navigation.search = "demo=true";
    const calls = mockApi({ ...base, "GET /api/jobs": () => found([job]) });
    renderWithQuery(<JobsPage />);
    expect(within(await screen.findByRole("article")).getByText("DEMO")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("not vacancies");
    expect(calls.some((call) => call.url.startsWith("/api/jobs?") && call.url.includes("demo=true"))).toBe(true);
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

  it("says when a vacancy is closed", async () => {
    mockApi({ "GET /api/auth/me": guest, "GET /api/jobs/8": () => ({ body: { ...detail, is_active: false, inactive_reason: "expired" } }) });
    renderWithQuery(<JobPage />);
    expect(await screen.findByText(/no longer available/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Apply/ })).not.toBeInTheDocument();
  });
});

describe("Job sources", () => {
  const provider: ProviderAdmin = {
    key: "adzuna", name: "Adzuna", homepage: "https://www.adzuna.com", coverage: "Many countries", status: "awaiting_configuration",
    supports_live_search: true, active_jobs: 0, last_success_at: null, enabled: true, configured: false, missing_settings: ["ADZUNA_APP_ID", "ADZUNA_APP_KEY"],
    documentation: "https://developer.adzuna.com", terms: "https://developer.adzuna.com", sync_interval_hours: 12, running: false, overdue: false,
    next_sync_at: null, consecutive_failures: 0, inactive_jobs: 0, last_run: null,
  }; // prettier-ignore
  const ready: ProviderAdmin = { ...provider, key: "arbeitnow", name: "Arbeitnow", status: "operational", configured: true, missing_settings: [] };

  it("names missing settings and starts a synchronisation", async () => {
    const calls = mockApi({
      "GET /api/admin/jobs/providers": () => ({ body: [provider, ready] }),
      "GET /api/admin/jobs/sync/logs": () => found([]),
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
