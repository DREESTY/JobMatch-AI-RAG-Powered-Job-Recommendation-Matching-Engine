"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { SearchX } from "lucide-react";

import { JobFilterFields } from "@/components/filters";
import { RecommendationCard } from "@/components/job-card";
import { GenerateButton, NeedsMatches, NeedsProfile, StaleNotice } from "@/components/match-status";
import { PageHeader } from "@/components/page-header";
import { Pagination } from "@/components/pagination";
import { EmptyState, ErrorState, LoadingCards } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field, Select } from "@/components/ui/field";
import { api } from "@/lib/api";
import { plural } from "@/lib/format";
import { useFacets, useProfile } from "@/lib/queries";
import type { RecommendationPage } from "@/lib/types";
import { useUrlState } from "@/lib/use-url-state";
import { cn } from "@/lib/utils";

const DEFAULTS = {
  title: "",
  company: "",
  location: "",
  category: "",
  experience_level: "",
  employment_type: "",
  min_score: "",
  page: "1",
};

export default function RecommendationsPage() {
  const [filters, setFilters] = useUrlState(DEFAULTS);
  const facets = useFacets();
  const profile = useProfile();
  const query = useQuery({
    queryKey: ["recommendations", filters],
    queryFn: ({ signal }) => api<RecommendationPage>("/recommendations", { query: filters, signal }),
    placeholderData: keepPreviousData,
  });
  const generated = Boolean(query.data?.generated_at);

  return (
    <>
      <title>Recommended jobs · JobMatch AI</title>
      <PageHeader
        title="Recommended jobs"
        description="The jobs that fit your profile best. Scores describe fit, not the chance of being hired."
        action={generated && !query.data?.is_stale ? <GenerateButton /> : undefined}
      />
      {query.isPending || profile.isPending ? (
        <LoadingCards className="h-80" />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : !generated ? (
        profile.data?.is_matchable ? <NeedsMatches /> : <NeedsProfile />
      ) : (
        <>
          {query.data.is_stale && <StaleNotice />}
          <Card className="mb-6 grid gap-4 p-4 sm:grid-cols-2 sm:p-5 lg:grid-cols-4">
            <JobFilterFields values={filters} categories={facets.data?.categories ?? []} onChange={setFilters} />
            <Field label="Minimum score">
              {(field) => (
                <Select {...field} value={filters.min_score} onChange={(event) => setFilters({ min_score: event.target.value })}>
                  <option value="">Any score</option>
                  {[50, 60, 70, 80].map((score) => (
                    <option key={score} value={score}>
                      {score} or higher
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Button variant="ghost" className="self-end" onClick={() => setFilters(DEFAULTS)}>
              Clear filters
            </Button>
          </Card>
          <p className="mb-4 text-sm font-semibold text-muted-foreground" aria-live="polite">
            {plural(query.data.total, "recommendation")}
          </p>
          {query.data.items.length ? (
            <div className={cn("grid gap-4 md:grid-cols-2 xl:grid-cols-3", query.isPlaceholderData && "opacity-60")}>
              {query.data.items.map((item) => (
                <RecommendationCard key={item.job.id} item={item} />
              ))}
            </div>
          ) : (
            <EmptyState icon={SearchX} title="No recommendation matches these filters" action={<Button onClick={() => setFilters(DEFAULTS)}>Clear filters</Button>}>
              Try a lower minimum score or fewer filters.
            </EmptyState>
          )}
          <Pagination page={query.data.page} pageSize={query.data.page_size} total={query.data.total} onChange={(page) => setFilters({ page: String(page) })} />
        </>
      )}
    </>
  );
}
