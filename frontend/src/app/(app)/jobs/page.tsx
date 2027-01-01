"use client";

import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { Plus, RadioTower, Search, SearchX, SlidersHorizontal } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useState } from "react";
import { toast } from "sonner";

import { CompanyDirectory, NoJobsYet, SourcesLine } from "@/components/catalogue";
import { filterBody, filterQuery, JobFilterFields, NO_FILTERS } from "@/components/filters";
import { JobCard } from "@/components/job-card";
import { PageHeader } from "@/components/page-header";
import { Pagination } from "@/components/pagination";
import { EmptyState, ErrorState, LoadingCards } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Select } from "@/components/ui/field";
import { api, errorMessage } from "@/lib/api";
import { EMPLOYMENT_LABELS, LEVEL_LABELS, plural, yearsLabel } from "@/lib/format";
import { useFacets, useInvalidateMatches, useMe } from "@/lib/queries";
import type { Job, LiveSearchResult, Page, SearchHit, SearchInterpretation, SearchResponse } from "@/lib/types";
import { useUrlState } from "@/lib/use-url-state";
import { cn } from "@/lib/utils";

const DEFAULTS = {
  ...NO_FILTERS,
  q: "",
  sort: "",
  page: "1",
};
const EXAMPLES = [
  "Python developer internship in Bengaluru",
  "Data analyst fresher jobs in Hyderabad",
  "AI engineer entry-level jobs in India",
  "Junior backend developer in Pune",
  "Remote machine learning jobs open to India",
];
/** Conditions that most searches here need, one click away. */
const QUICK = [
  { label: "Direct employers", on: { source_type: "direct" }, off: { source_type: "" } },
  { label: "Early career", on: { early_career: "true" }, off: { early_career: "" } },
  { label: "Internships", on: { employment_type: "internship" }, off: { employment_type: "" } },
  { label: "Remote for India", on: { market: "remote_india" }, off: { market: NO_FILTERS.market } },
];
const PAGE_SIZE = 12;

interface Results extends Page<Partial<SearchHit> & { job: Job }> {
  interpretation?: SearchInterpretation;
}

async function loadJobs(state: typeof DEFAULTS, signal: AbortSignal): Promise<Results> {
  const { q, sort, page } = state;
  if (q.trim().length < 2) {
    const result = await api<Page<Job>>("/jobs", {
      query: { ...filterQuery(state), sort: sort === "relevance" || !sort ? "priority" : sort, page, page_size: PAGE_SIZE },
      signal,
    });
    return { ...result, items: result.items.map((job) => ({ job })) };
  }
  return api<SearchResponse>("/jobs/search", {
    method: "POST",
    signal,
    json: { query: q, sort: sort || "relevance", page: Number(page) || 1, page_size: PAGE_SIZE, filters: filterBody(state) },
  });
}

export default function JobsPage() {
  const [state, setState] = useUrlState(DEFAULTS);
  const me = useMe();
  const facets = useFacets();
  const activeFilters = Object.keys(NO_FILTERS).filter((key) => state[key as keyof typeof NO_FILTERS] !== NO_FILTERS[key as keyof typeof NO_FILTERS]).length;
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
          me.data && (
            <Button asChild variant="outline">
              <Link href="/jobs/import">
                <Plus aria-hidden /> Add jobs
              </Link>
            </Button>
          )
        }
      />
      {/* The key resets the field when the query changes through an example or "back". */}
      <SearchBox key={state.q} query={state.q} busy={results.isFetching} onSearch={(q) => setState({ q, sort: "" })} />
      <SourcesLine />

      <div className="mt-5 mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="outline" size="sm" aria-expanded={showFilters} onClick={() => setShowFilters(!showFilters)}>
            <SlidersHorizontal aria-hidden /> Filters {activeFilters > 0 && `(${activeFilters})`}
          </Button>
          <div role="group" aria-label="Quick filters" className="flex flex-wrap gap-2">
            {QUICK.map(({ label, on, off }) => {
              const active = Object.entries(on).every(([key, value]) => state[key as keyof typeof DEFAULTS] === value);
              return (
                <button key={label} type="button" aria-pressed={active} onClick={() => setState(active ? off : on)} className={cn("rounded-full border px-3 py-1.5 text-[13px] font-semibold", active ? "border-primary bg-primary-soft text-primary-hover" : "bg-card text-muted-foreground hover:bg-muted")}>
                  {label}
                </button>
              );
            })}
          </div>
        </div>
        <label className="flex max-w-full items-center gap-2 text-sm font-semibold whitespace-nowrap text-muted-foreground">
          Sort by
          <Select className="h-8 w-auto min-w-0 text-foreground" value={state.sort || (state.q ? "relevance" : "priority")} onChange={(event) => setState({ sort: event.target.value })}>
            {state.q ? <option value="relevance">Relevance</option> : <option value="priority">Best for India, early career first</option>}
            <option value="newest">Date posted</option>
            <option value="title">Title</option>
            <option value="company">Company</option>
          </Select>
        </label>
      </div>
      {showFilters && (
        <Card className="mb-6 grid gap-4 p-4 sm:grid-cols-2 sm:p-5 lg:grid-cols-4">
          <JobFilterFields values={state} facets={facets.data} onChange={setState} />
          <Button variant="ghost" className="self-end" onClick={() => setState(NO_FILTERS)}>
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
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm font-semibold text-muted-foreground" aria-live="polite">
              {plural(results.data.total, "job")}
            </p>
            {me.data && state.q.trim().length >= 2 && <LiveSearch query={state.q} />}
          </div>
          {results.data.items.length ? (
            <div className={cn("grid gap-4 md:grid-cols-2 xl:grid-cols-3", results.isPlaceholderData && "opacity-60")}>
              {results.data.items.map((item) => (
                <JobCard key={item.job.id} job={item.job} score={item.match_score}>
                  <SkillList job={item.job} highlighted={item.matched_query_skills} />
                </JobCard>
              ))}
            </div>
          ) : facets.data && !facets.data.categories.length ? (
            <NoJobsYet />
          ) : (
            <EmptyState icon={SearchX} title="No jobs found" action={<Button onClick={() => setState(DEFAULTS)}>Show all jobs</Button>}>
              Try other words or remove a filter.
            </EmptyState>
          )}
          <Pagination page={results.data.page} pageSize={results.data.page_size} total={results.data.total} onChange={(page) => setState({ page: String(page) })} />
          <CompanyDirectory />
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

/** Asks the job boards themselves, for listings that are not stored here yet. */
function LiveSearch({ query }: { query: string }) {
  const invalidate = useInvalidateMatches();
  const search = useMutation({
    mutationFn: () => api<LiveSearchResult>("/jobs/search/live", { method: "POST", json: { query: query.slice(0, 200) } }),
    onSuccess: async (result) => {
      if (result.new) await invalidate();
      const names = result.sources.map((source) => source.name).join(", ");
      if (result.new) toast.success(`${plural(result.new, "new job")} found on ${names}`);
      else if (result.sources.some((source) => ["searched", "recently_searched"].includes(source.status))) toast.info(`No new jobs on ${names} for this search`);
      else toast.error("The job boards cannot be searched right now. Please try again later.");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  return (
    <div className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1">
      {search.isPending && <span role="status" className="text-[13px] text-muted-foreground">This can take up to a minute.</span>}
      <Button variant="outline" size="sm" loading={search.isPending} onClick={() => search.mutate()} title="Sends only your search words to the job boards">
        {!search.isPending && <RadioTower aria-hidden />} {search.isPending ? "Searching job boards…" : "Search job boards now"}
      </Button>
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
    value.graduate_program && "Graduate programme",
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
      {value.relaxation && <span className="text-warning">{value.relaxation}</span>}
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
