"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import Link from "next/link";

import { CatalogueSwitch, DemoNotice, NoRealJobs } from "@/components/catalogue";
import { BarChart } from "@/components/charts/bar-chart";
import { GenerateButton, NeedsMatches, NeedsProfile, StaleNotice } from "@/components/match-status";
import { PageHeader } from "@/components/page-header";
import { ScoreRing } from "@/components/score-ring";
import { ErrorState, Skeleton } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { api } from "@/lib/api";
import { plural, timeAgo } from "@/lib/format";
import { useFacets, useMe } from "@/lib/queries";
import type { CatalogueStatistics, Dashboard, NamedCount } from "@/lib/types";
import { useUrlState } from "@/lib/use-url-state";

const DEFAULTS = { demo: "" };

export default function DashboardPage() {
  const me = useMe();
  const [state, setState] = useUrlState(DEFAULTS);
  const demo = state.demo === "true";
  const dashboard = useQuery({ queryKey: ["dashboard", demo], queryFn: () => api<Dashboard>("/analysis/dashboard", { query: { demo } }) });
  const data = dashboard.data;
  return (
    <>
      <title>Dashboard · JobMatch AI</title>
      <PageHeader
        title={`Hello, ${me.data?.name.split(" ")[0] ?? ""}`}
        description={data?.generated_at ? `Matches calculated ${timeAgo(data.generated_at)}.` : "Your matches at a glance."}
        action={data?.recommended_jobs && !data.is_stale ? <GenerateButton demo={demo} /> : undefined}
      />
      <div className="mb-5">
        <CatalogueSwitch demo={demo} onChange={(value) => setState({ demo: value ? "true" : "" })} />
      </div>
      {demo && <DemoNotice />}
      {dashboard.isPending ? (
        <div role="status" aria-label="Loading" className="space-y-5">
          <Skeleton className="h-32" />
          <Skeleton className="h-80" />
        </div>
      ) : dashboard.isError ? (
        <ErrorState error={dashboard.error} onRetry={() => dashboard.refetch()} />
      ) : (
        <DashboardContent data={dashboard.data} demo={demo} onShowDemo={() => setState({ demo: "true" })} />
      )}
    </>
  );
}

function DashboardContent({ data, demo, onShowDemo }: { data: Dashboard; demo: boolean; onShowDemo: () => void }) {
  const facets = useFacets(demo);
  const noJobs = !demo && facets.data?.categories.length === 0;
  const hasMatches = data.recommended_jobs > 0;
  return (
    <div className="space-y-5">
      {data.is_stale && hasMatches && <StaleNotice demo={demo} />}
      <Stats data={data} demo={demo} />
      {!data.has_profile ? (
        <NeedsProfile />
      ) : noJobs && !hasMatches ? (
        <NoRealJobs onShowDemo={onShowDemo} />
      ) : !hasMatches ? (
        <NeedsMatches demo={demo} />
      ) : (
        <>
          <div className="grid gap-5 xl:grid-cols-[1.15fr_1fr]">
            <TopMatches data={data} demo={demo} />
            <Card>
              <CardHeader title="Match scores" description="Recommended jobs by score range" />
              <BarChart
                layout="columns"
                unit="jobs"
                caption="Number of recommended jobs by score range"
                data={data.score_distribution.map((bucket) => ({ label: bucket.label.replace("-", "–"), value: bucket.count }))}
              />
            </Card>
          </div>
          <div className="grid gap-5 lg:grid-cols-3">
            <Card>
              <CardHeader title="By category" description="Where your recommendations are" />
              <BarChart
                unit="jobs"
                caption="Recommended jobs by category"
                data={data.by_category.slice(0, 8).map((item) => ({ label: item.category, value: item.count, note: `Average score ${item.average_score}` }))}
              />
            </Card>
            <Card>
              <CardHeader title="Skills that match" description="Requested by your recommended jobs" />
              <BarChart unit="jobs" caption="Most frequently matched skills" data={data.top_matched_skills.map((item) => ({ label: item.skill, value: item.count }))} />
            </Card>
            <Card>
              <CardHeader
                title="Skills you are missing"
                description="Requested, but not in your profile"
                action={
                  <Button asChild variant="ghost" size="sm" className="-mr-2">
                    <Link href={demo ? "/skill-gaps?demo=true" : "/skill-gaps"}>
                      Analyse <ArrowRight aria-hidden />
                    </Link>
                  </Button>
                }
              />
              {data.top_missing_skills.length ? (
                <BarChart unit="jobs" caption="Most frequently missing skills" data={data.top_missing_skills.map((item) => ({ label: item.skill, value: item.count }))} />
              ) : (
                <p className="text-sm text-muted-foreground">Your profile covers every skill these jobs ask for.</p>
              )}
            </Card>
          </div>
        </>
      )}
      {!demo && data.catalogue.active_jobs > 0 && <Discovery data={data.catalogue} />}
    </div>
  );
}

function Discovery({ data }: { data: CatalogueStatistics }) {
  const bars = (items: NamedCount[]) => items.slice(0, 8).map((item) => ({ label: item.name, value: item.count }));
  return (
    <section aria-labelledby="discovery">
      <h2 id="discovery" className="mt-9 mb-4 text-lg font-bold">
        Real jobs that are open now
      </h2>
      <div className="grid gap-5 lg:grid-cols-3">
        <Card>
          <CardHeader title="By source" description={`${plural(data.new_last_7_days, "job")} discovered in the last 7 days`} />
          <BarChart unit="jobs" caption="Open jobs by source" data={bars(data.by_source)} />
        </Card>
        <Card>
          <CardHeader title="By category" description="The largest categories" />
          <BarChart unit="jobs" caption="Open jobs by category" data={bars(data.by_category)} />
        </Card>
        <Card>
          <CardHeader title="By location" description={`${plural(data.remote_jobs, "job")} can be done remotely`} />
          <BarChart unit="jobs" caption="Open jobs by country" data={bars(data.by_country)} />
        </Card>
      </div>
    </section>
  );
}

function Stats({ data, demo }: { data: Dashboard; demo: boolean }) {
  const stats = [
    demo
      ? { label: "Demo jobs", value: data.catalogue.demo_jobs.toLocaleString("en"), note: "Made up, not vacancies" }
      : {
          label: "Real jobs open now",
          value: data.catalogue.active_jobs.toLocaleString("en"),
          note: `${data.catalogue.new_last_24_hours.toLocaleString("en")} discovered in the last 24 hours`,
        },
    { label: "Jobs that match you", value: data.recommended_jobs.toLocaleString("en"), note: "Above the minimum score" },
    { label: "Average match score", value: data.average_score?.toFixed(1) ?? "–", note: "Across your recommendations" },
  ];
  return (
    <dl className="grid overflow-hidden rounded-2xl border bg-card shadow-card sm:grid-cols-3">
      {stats.map((stat) => (
        <div key={stat.label} className="border-b p-5 last:border-b-0 sm:border-r sm:border-b-0 sm:p-6 sm:last:border-r-0">
          <dt className="text-sm font-semibold text-muted-foreground">{stat.label}</dt>
          <dd className="mt-2 text-4xl font-extrabold tracking-tight">{stat.value}</dd>
          <dd className="mt-1.5 text-[13px] text-muted-foreground">{stat.note}</dd>
        </div>
      ))}
    </dl>
  );
}

function TopMatches({ data, demo }: { data: Dashboard; demo: boolean }) {
  return (
    <Card>
      <CardHeader
        title="Your best recent matches"
        action={
          <Button asChild variant="ghost" size="sm" className="-mr-2">
            <Link href={demo ? "/recommendations?demo=true" : "/recommendations"}>
              All {plural(data.recommended_jobs, "match", "matches")} <ArrowRight aria-hidden />
            </Link>
          </Button>
        }
      />
      <ul className="-mx-3 -mb-2">
        {data.recent_matches.map((item) => (
          <li key={item.job.id}>
            <Link href={`/jobs/${item.job.id}`} className="flex items-center gap-4 rounded-xl px-3 py-2.5 hover:bg-muted">
              <ScoreRing score={item.score} size={46} />
              <span className="min-w-0 flex-1">
                <span className="block truncate font-bold">{item.job.title}</span>
                <span className="block truncate text-[13px] text-muted-foreground">
                  {[item.job.company, item.job.location].filter(Boolean).join(", ")}
                </span>
              </span>
              {item.skill_match_percent !== null && (
                <span className="hidden text-right text-[13px] text-muted-foreground sm:block">
                  <span className="block font-bold text-foreground tabular-nums">{Math.round(item.skill_match_percent)}%</span> of skills
                </span>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}
