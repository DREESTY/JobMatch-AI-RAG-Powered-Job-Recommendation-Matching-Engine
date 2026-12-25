"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Plus, Search, SearchX, SlidersHorizontal } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useState } from "react";

import { JobFilterFields } from "@/components/filters";
import { JobCard } from "@/components/job-card";
import { PageHeader } from "@/components/page-header";
import { Pagination } from "@/components/pagination";
import { EmptyState, ErrorState, LoadingCards } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Select } from "@/components/ui/field";
import { api } from "@/lib/api";
import { EMPLOYMENT_LABELS, LEVEL_LABELS, plural, yearsLabel } from "@/lib/format";
import { useFacets } from "@/lib/queries";
import type { Job, Page, SearchHit, SearchInterpretation, SearchResponse } from "@/lib/types";
import { useUrlState } from "@/lib/use-url-state";
import { cn } from "@/lib/utils";

const DEFAULTS = {
  q: "",
  title: "",
  company: "",
  location: "",
  category: "",
  experience_level: "",
  employment_type: "",
  remote_only: "",
  sort: "",
  page: "1",
};
const EXAMPLES = [
  "Entry-level Python developer jobs",
  "Data analyst internships requiring SQL and Python",
  "AI/ML roles for candidates with NLP experience",
];
const PAGE_SIZE = 12;

interface Results extends Page<Partial<SearchHit> & { job: Job }> {
  interpretation?: SearchInterpretation;
}

async function loadJobs(state: typeof DEFAULTS, signal: AbortSignal): Promise<Results> {
  const { q, sort, page, remote_only, experience_level, employment_type, ...text } = state;
  if (q.trim().length < 2) {
    const result = await api<Page<Job>>("/jobs", {
      query: { ...text, experience_level, employment_type, remote_only, sort: sort === "relevance" ? "" : sort, page, page_size: PAGE_SIZE },
      signal,
    });
    return { ...result, items: result.items.map((job) => ({ job })) };
  }
  return api<SearchResponse>("/jobs/search", {
    method: "POST",
    signal,
    json: {
      query: q,
      sort: sort || "relevance",
      page: Number(page) || 1,
      page_size: PAGE_SIZE,
      filters: {
        ...text,
        experience_level: experience_level || null,
        employment_type: employment_type || null,
        remote_only: remote_only === "true",
      },
    },
  });
}

export default function JobsPage() {
  const [state, setState] = useUrlState(DEFAULTS);
  const facets = useFacets();
  const activeFilters = (["title", "company", "location", "category", "experience_level", "employment_type", "remote_only"] as const).filter((key) => state[key]).length;
  const [showFilters, setShowFilters] = useState(activeFilters > 0);
  const results = useQuery({
    queryKey: ["jobs", state],
    queryFn: ({ signal }) => loadJobs(state, signal),
    placeholderData: keepPreviousData,
  });

  return (
    <>
      <title>Find jobs · JobMatch AI</title>
      <PageHeader
        title="Find jobs"
        description="Describe the job you want in your own words."
        action={
          <Button asChild variant="outline">
            <Link href="/jobs/import">
              <Plus aria-hidden /> Add jobs
            </Link>
          </Button>
        }
      />
      {/* The key resets the field when the query changes through an example or "back". */}
      <SearchBox key={state.q} query={state.q} busy={results.isFetching} onSearch={(q) => setState({ q, sort: "" })} />

      <div className="mt-5 mb-5 flex flex-wrap items-center justify-between gap-3">
        <Button variant="outline" size="sm" aria-expanded={showFilters} onClick={() => setShowFilters(!showFilters)}>
          <SlidersHorizontal aria-hidden /> Filters {activeFilters > 0 && `(${activeFilters})`}
        </Button>
        <label className="flex items-center gap-2 text-sm font-semibold text-muted-foreground">
          Sort by
          <Select className="h-8 w-auto text-foreground" value={state.sort || (state.q ? "relevance" : "newest")} onChange={(event) => setState({ sort: event.target.value })}>
            {state.q && <option value="relevance">Relevance</option>}
            <option value="newest">Newest</option>
            <option value="title">Title</option>
            <option value="company">Company</option>
          </Select>
        </label>
      </div>
      {showFilters && (
        <Card className="mb-6 grid gap-4 p-4 sm:grid-cols-2 sm:p-5 lg:grid-cols-4">
          <JobFilterFields values={state} categories={facets.data?.categories ?? []} onChange={setState} />
          <label className="flex h-10 items-center gap-2.5 self-end text-sm font-semibold">
            <input type="checkbox" className="size-4 accent-primary" checked={state.remote_only === "true"} onChange={(event) => setState({ remote_only: event.target.checked ? "true" : "" })} />
            Remote only
          </label>
          <Button variant="ghost" className="self-end" onClick={() => setState({ ...DEFAULTS, q: state.q })}>
            Clear filters
          </Button>
        </Card>
      )}

      {results.isPending ? (
        <LoadingCards className="h-72" />
      ) : results.isError ? (
        <ErrorState error={results.error} onRetry={() => results.refetch()} />
      ) : (
        <>
          {results.data.interpretation && <Interpretation value={results.data.interpretation} />}
          <p className="mb-4 text-sm font-semibold text-muted-foreground" aria-live="polite">
            {plural(results.data.total, "job")}
          </p>
          {results.data.items.length ? (
            <div className={cn("grid gap-4 md:grid-cols-2 xl:grid-cols-3", results.isPlaceholderData && "opacity-60")}>
              {results.data.items.map((item) => (
                <JobCard key={item.job.id} job={item.job} score={item.match_score}>
                  <SkillList job={item.job} highlighted={item.matched_query_skills} />
                </JobCard>
              ))}
            </div>
          ) : (
            <EmptyState icon={SearchX} title="No jobs found" action={<Button onClick={() => setState(DEFAULTS)}>Show all jobs</Button>}>
              Try other words or remove a filter. You can also add your own jobs.
            </EmptyState>
          )}
          <Pagination page={results.data.page} pageSize={results.data.page_size} total={results.data.total} onChange={(page) => setState({ page: String(page) })} />
        </>
      )}
    </>
  );
}

function SearchBox({ query, busy, onSearch }: { query: string; busy: boolean; onSearch: (query: string) => void }) {
  const [draft, setDraft] = useState(query);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSearch(draft.trim());
  };
  return (
    <div className="rounded-2xl bg-navy p-4 [background-image:radial-gradient(36rem_14rem_at_100%_0%,#5b38d899,transparent)] sm:p-6">
      <form role="search" onSubmit={submit} className="flex flex-col gap-2 rounded-2xl bg-white p-2 sm:flex-row">
        <div className="flex flex-1 items-center gap-3 pl-3">
          <Search className="size-5 shrink-0 text-muted-foreground" aria-hidden />
          <input
            type="search"
            aria-label="Search jobs"
            value={draft}
            maxLength={500}
            onChange={(event) => setDraft(event.target.value)}
            placeholder="Remote backend jobs with Python and PostgreSQL"
            className="h-11 w-full min-w-0 bg-transparent text-[15px] outline-none"
          />
        </div>
        <Button type="submit" size="lg" className="h-11" loading={busy && Boolean(query)}>
          Search
        </Button>
      </form>
      <div className="mt-3 flex flex-wrap gap-2">
        {EXAMPLES.map((example) => (
          <button key={example} type="button" onClick={() => onSearch(example)} className="rounded-full bg-white/10 px-3 py-1.5 text-left text-[13px] font-medium text-white/85 hover:bg-white/20">
            {example}
          </button>
        ))}
      </div>
    </div>
  );
}

function Interpretation({ value }: { value: SearchInterpretation }) {
  const parts = [
    ...value.skills,
    value.experience_level && LEVEL_LABELS[value.experience_level],
    value.employment_type && EMPLOYMENT_LABELS[value.employment_type],
    value.location,
    value.remote && "Remote",
  ].filter(Boolean) as string[];
  if (!parts.length) return null;
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
      <span className="font-semibold text-muted-foreground">Understood as</span>
      {parts.map((part) => (
        <Badge key={part} tone="primary">
          {part}
        </Badge>
      ))}
      {value.relaxed && <span className="text-warning">No job meets all of this, so level, type and location were ignored.</span>}
    </div>
  );
}

function SkillList({ job, highlighted = [] }: { job: Job; highlighted?: string[] }) {
  const skills = [...highlighted, ...job.required_skills.filter((skill) => !highlighted.includes(skill))];
  const years = yearsLabel(job);
  return (
    <>
      <ul className="flex flex-wrap gap-1.5" aria-label="Skills">
        {skills.slice(0, 6).map((skill) => (
          <li key={skill}>
            <Badge tone={highlighted.includes(skill) ? "primary" : "outline"}>{skill}</Badge>
          </li>
        ))}
      </ul>
      {years && <p className="mt-3 text-[13px] text-muted-foreground">{years} of experience</p>}
    </>
  );
}
