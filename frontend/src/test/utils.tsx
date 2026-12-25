import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { vi } from "vitest";

import type { Job, Profile } from "@/lib/types";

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
  is_remote: false,
  category: "Analytics",
  experience_level: "mid",
  employment_type: "full_time",
  min_years: 2,
  max_years: 5,
  required_skills: ["SQL", "Excel"],
  preferred_skills: ["Tableau"],
  source: "Synthetic demo data",
  source_url: null,
  is_synthetic: true,
  created_at: "2026-01-01T00:00:00Z",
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
