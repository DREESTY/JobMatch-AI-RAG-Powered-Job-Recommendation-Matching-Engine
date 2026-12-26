import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { vi } from "vitest";

import type { CatalogueStatistics, Job, Profile } from "@/lib/types";

export function renderWithQuery(element: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return { client, ...render(<QueryClientProvider client={client}>{element}</QueryClientProvider>) };
}

type Reply = { status?: number; body?: unknown };
type Handler = (request: { url: string; method: string; json: unknown }) => Reply;

/** Replaces fetch. Routes are "METHOD /path"; the query string is not part of the key. */
export function mockApi(routes: Record<string, Handler>) {
  const calls: { url: string; method: string; json: unknown }[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET";
    const json = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
    const call = { url, method, json };
    calls.push(call);
    const handler = routes[`${method} ${url.split("?")[0]}`];
    if (!handler) throw new Error(`Unexpected request: ${method} ${url}`);
    const { status = 200, body = null } = handler(call);
    return new Response(status === 204 ? null : JSON.stringify(body), { status });
  });
  return calls;
}

export const job: Job = {
  id: 7,
  title: "Data Analyst",
  company: "Northwind Labs (Demo)",
  location: "Pune, India",
  countries: ["India"],
  remote_status: null,
  category: "Analytics",
  experience_level: "mid",
  employment_type: "full_time",
  min_years: 2,
  max_years: 5,
  required_skills: ["SQL", "Excel"],
  preferred_skills: ["Tableau"],
  salary_min: null,
  salary_max: null,
  salary_currency: null,
  salary_period: null,
  salary_text: null,
  source_name: "Synthetic demo data",
  external_job_id: null,
  source_url: null,
  original_application_url: null,
  source_published_at: null,
  source_date_is_update: false,
  first_seen_at: "2026-01-01T00:00:00Z",
  last_seen_at: "2026-01-01T00:00:00Z",
  last_verified_at: null,
  expires_at: null,
  is_active: true,
  is_demo: true,
};

export const realJob: Job = {
  ...job,
  id: 8,
  company: "Northwind Labs",
  remote_status: "remote",
  source_name: "Himalayas",
  external_job_id: "northwind/jobs/data-analyst",
  source_url: "https://himalayas.app/companies/northwind/jobs/data-analyst?utm_source=api",
  original_application_url: "https://himalayas.app/companies/northwind/jobs/data-analyst?utm_source=api",
  source_published_at: "2026-01-01T00:00:00Z",
  last_verified_at: "2026-01-02T00:00:00Z",
  is_demo: false,
};

export const statistics: CatalogueStatistics = {
  active_jobs: 1,
  new_last_24_hours: 1,
  new_last_7_days: 1,
  remote_jobs: 1,
  demo_jobs: 120,
  by_category: [],
  by_country: [],
  by_source: [{ name: "Himalayas", count: 1 }],
};

export const profile: Profile = {
  name: "Priya Sharma",
  email: "priya@example.com",
  headline: "Data Analyst",
  summary: "",
  phone: "",
  skills: ["Python", "SQL"],
  education: [],
  experience: [{ title: "Analyst", company: "Acme", period: "2023 - 2024", description: "Reports" }],
  projects: [],
  certifications: [],
  years_experience: 2,
  experience_level: "mid",
  preferred_roles: [],
  preferred_locations: [],
  open_to_remote: true,
  skills_by_category: { Programming: ["Python", "SQL"] },
  resume_filename: "resume.pdf",
  resume_uploaded_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  is_matchable: true,
};
