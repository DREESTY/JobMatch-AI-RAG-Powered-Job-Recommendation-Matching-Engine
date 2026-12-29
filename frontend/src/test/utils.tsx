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
type Call = { url: string; method: string; json: unknown; headers: Record<string, string> };
type Handler = (request: Call) => Reply;

/** Replaces fetch. Routes are "METHOD /path"; the query string is not part of the key. */
export function mockApi(routes: Record<string, Handler>) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET";
    const json = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
    const call = { url, method, json, headers: { ...(init.headers as Record<string, string>) } };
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
  company: "Northwind Labs",
  location: "Pune, India",
  countries: ["India"],
  city_names: ["Pune"],
  remote_status: null,
  remote_scope: null,
  india_eligible: true,
  category: "Analytics",
  experience_level: "mid",
  employment_type: "full_time",
  is_graduate_program: false,
  department: null,
  min_years: 2,
  max_years: 5,
  required_skills: ["SQL", "Excel"],
  preferred_skills: ["Tableau"],
  salary_min: null,
  salary_max: null,
  salary_currency: null,
  salary_period: null,
  salary_text: null,
  source_name: "Added by you",
  source_type: null,
  ats_provider: null,
  employer_careers_url: null,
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
  link_status: null,
};

export const realJob: Job = {
  ...job,
  id: 8,
  remote_status: "remote",
  remote_scope: "worldwide",
  source_name: "Himalayas",
  source_type: "JOB_AGGREGATOR",
  external_job_id: "northwind/jobs/data-analyst",
  source_url: "https://himalayas.app/companies/northwind/jobs/data-analyst?utm_source=api",
  original_application_url: "https://himalayas.app/companies/northwind/jobs/data-analyst?utm_source=api",
  source_published_at: "2026-01-01T00:00:00Z",
  last_verified_at: "2026-01-02T00:00:00Z",
};

export const employerJob: Job = {
  ...realJob,
  id: 9,
  remote_status: null,
  remote_scope: null,
  source_name: "Greenhouse",
  source_type: "DIRECT_EMPLOYER",
  ats_provider: "greenhouse",
  employer_careers_url: "https://northwind.example/careers",
  original_application_url: "https://northwind.example/careers/9",
};

export const statistics: CatalogueStatistics = {
  active_jobs: 1,
  new_last_24_hours: 1,
  new_last_7_days: 1,
  remote_jobs: 1,
  in_india_jobs: 1,
  remote_india_jobs: 0,
  remote_unknown_jobs: 0,
  direct_employer_jobs: 0,
  aggregator_jobs: 1,
  early_career_jobs: 0,
  employers: 0,
  last_success_at: null,
  by_city: [],
  by_employment_type: [],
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
  experience: [{ kind: "professional", title: "Analyst", company: "Acme", period: "2023 - 2024", description: "Reports" }],
  projects: [],
  certifications: [],
  years_experience: 2,
  experience_level: "mid",
  preferred_roles: [],
  preferred_locations: [],
  open_to_remote: true,
  preferred_job_types: [],
  strict_experience: false,
  skills_by_category: { Programming: ["Python", "SQL"] },
  resume_filename: "resume.pdf",
  resume_uploaded_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  is_matchable: true,
  experience_summary: { professional_months: 14, internship_months: 3, research_months: 0 },
  extraction_confidence: { skills: "high", education: "low" },
};
