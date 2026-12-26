"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowUp, CircleCheck, CircleDashed, PartyPopper } from "lucide-react";
import Link from "next/link";

import { CatalogueSwitch, DemoNotice } from "@/components/catalogue";
import { NeedsMatches, NeedsProfile } from "@/components/match-status";
import { Meter } from "@/components/meter";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState, Skeleton } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import { Select } from "@/components/ui/field";
import { api, ApiError } from "@/lib/api";
import { plural } from "@/lib/format";
import type { Dashboard, SkillGap, SkillGapReport } from "@/lib/types";
import { useUrlState } from "@/lib/use-url-state";

const DEFAULTS = { category: "", demo: "" };

export default function SkillGapsPage() {
  const [state, setState] = useUrlState(DEFAULTS);
  const demo = state.demo === "true";
  const report = useQuery({
    queryKey: ["skill-gaps", state],
    queryFn: () => api<SkillGapReport>("/analysis/skill-gaps", { query: state }),
  });
  const dashboard = useQuery({ queryKey: ["dashboard", demo], queryFn: () => api<Dashboard>("/analysis/dashboard", { query: { demo } }) });
  const categories = dashboard.data?.by_category.map((item) => item.category) ?? [];
  const needsProfile = report.error instanceof ApiError && report.error.code === "profile_required";

  return (
    <>
      <title>Skill gaps · JobMatch AI</title>
      <PageHeader
        title="Skill gaps"
        description={report.data?.jobs_analysed ? `Your profile compared with ${plural(report.data.jobs_analysed, "recommended job")}.` : "Your profile compared with your recommended jobs."}
        action={
          categories.length > 1 && (
            <Select aria-label="Job category" className="w-auto" value={state.category} onChange={(event) => setState({ category: event.target.value })}>
              <option value="">All categories</option>
              {categories.map((category) => (
                <option key={category}>{category}</option>
              ))}
            </Select>
          )
        }
      />
      <div className="mb-5">
        <CatalogueSwitch demo={demo} onChange={(value) => setState({ category: "", demo: value ? "true" : "" })} />
      </div>
      {demo && <DemoNotice />}
      {report.isPending ? (
        <div role="status" aria-label="Loading" className="space-y-5">
          <Skeleton className="h-56" />
          <Skeleton className="h-96" />
        </div>
      ) : needsProfile ? (
        <NeedsProfile />
      ) : report.isError ? (
        <ErrorState error={report.error} onRetry={() => report.refetch()} />
      ) : !report.data.jobs_analysed && !state.category ? (
        <NeedsMatches demo={demo} />
      ) : (
        <Report data={report.data} />
      )}
    </>
  );
}

function Report({ data }: { data: SkillGapReport }) {
  const demanded = data.possessed.filter((skill) => skill.demanded_in > 0);
  const others = data.possessed.filter((skill) => skill.demanded_in === 0);
  return (
    <div className="space-y-5">
      {data.top_opportunities.length > 0 ? (
        <Card>
          <CardHeader
            title="Skills that would raise your scores the most"
            description="Your matches were scored again as if you had each skill. The number is the average gain in points across all analysed jobs."
          />
          <ol className="grid gap-x-8 gap-y-5 md:grid-cols-2">
            {data.top_opportunities.map((gap, index) => (
              <li key={gap.skill} className="flex gap-4">
                <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary-soft text-sm font-extrabold text-primary">{index + 1}</span>
                <div className="min-w-0">
                  <p className="flex flex-wrap items-center gap-2 font-bold">
                    {gap.skill}
                    <Badge tone="success">
                      <ArrowUp aria-hidden /> {gap.average_score_gain.toFixed(1)} points
                    </Badge>
                  </p>
                  <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{gap.recommendation}</p>
                </div>
              </li>
            ))}
          </ol>
        </Card>
      ) : (
        <EmptyState icon={PartyPopper} title="No gaps found">
          Your profile covers every skill that these jobs name.
        </EmptyState>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <GapList title="Missing required skills" description="Named as a requirement by at least one job" gaps={data.missing_required} countKey="required_in" total={data.jobs_analysed} />
        <GapList title="Missing preferred skills" description="Nice to have, never a requirement" gaps={data.missing_preferred} countKey="preferred_in" total={data.jobs_analysed} />
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Coverage by area" description="How many of the requested skills you have" />
          <ul className="space-y-4">
            {data.coverage.map((item) => (
              <li key={item.category}>
                <div className="mb-1.5 flex justify-between text-sm">
                  <span className="font-semibold">{item.category}</span>
                  <span className="text-muted-foreground tabular-nums">
                    {item.possessed} of {item.demanded}
                  </span>
                </div>
                <Meter value={(item.possessed / item.demanded) * 100} label={`${item.category} coverage`} />
              </li>
            ))}
          </ul>
        </Card>
        <Card>
          <CardHeader title="Skills you have" description="With the number of jobs that ask for each" />
          <ul className="flex flex-wrap gap-2">
            {demanded.map((skill) => (
              <li key={skill.skill}>
                <Badge tone={skill.demonstrated ? "success" : "warning"}>
                  {skill.demonstrated ? <CircleCheck aria-hidden /> : <CircleDashed aria-hidden />} {skill.skill}
                  <span className="font-medium tabular-nums">· {skill.demanded_in}</span>
                </Badge>
              </li>
            ))}
          </ul>
          <p className="mt-4 flex flex-wrap gap-x-5 gap-y-1 text-[13px] text-muted-foreground">
            <span className="flex items-center gap-1.5">
              <CircleCheck className="size-3.5 text-success" aria-hidden /> Shown in experience or projects
            </span>
            <span className="flex items-center gap-1.5">
              <CircleDashed className="size-3.5 text-warning" aria-hidden /> Only listed
            </span>
          </p>
          {others.length > 0 && (
            <p className="mt-4 border-t pt-4 text-sm text-muted-foreground">
              <span className="font-semibold text-foreground">Not requested by these jobs:</span> {others.map((skill) => skill.skill).join(", ")}
            </p>
          )}
        </Card>
      </div>

      {data.profile_suggestions.length > 0 && (
        <Card>
          <CardHeader title="Improve how your profile reads" description="You already have this. Make it visible." />
          <ul className="space-y-3 text-[15px] leading-relaxed">
            {data.profile_suggestions.map((text) => (
              <li key={text} className="border-l-2 border-primary/40 pl-4">
                {text}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

interface GapListProps {
  title: string;
  description: string;
  gaps: SkillGap[];
  countKey: "required_in" | "preferred_in";
  total: number;
}

function GapList({ title, description, gaps, countKey, total }: GapListProps) {
  return (
    <Card>
      <CardHeader title={title} description={description} />
      {gaps.length === 0 && <p className="text-sm text-muted-foreground">None. Well covered.</p>}
      <ul className="divide-y">
        {gaps.map((gap) => (
          <li key={gap.skill}>
            <details className="group py-3">
              <summary className="flex list-none items-center gap-4 [&::-webkit-details-marker]:hidden">
                <span className="w-36 shrink-0 truncate text-sm font-semibold sm:w-44">{gap.skill}</span>
                <Meter className="flex-1" value={(gap[countKey] / total) * 100} label={`Share of jobs asking for ${gap.skill}`} />
                <span className="w-14 text-right text-[13px] text-muted-foreground tabular-nums">{plural(gap[countKey], "job")}</span>
              </summary>
              <div className="mt-3 rounded-xl bg-background p-4 text-sm leading-relaxed">
                <p>{gap.recommendation}</p>
                <p className="mt-3 font-semibold">Asked for in</p>
                <ul className="mt-1 space-y-1">
                  {gap.example_jobs.map((job) => (
                    <li key={job.id}>
                      <Link className="font-medium text-primary hover:underline" href={`/jobs/${job.id}`}>
                        {job.title}
                      </Link>
                      <span className="text-muted-foreground">, {job.company}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </details>
          </li>
        ))}
      </ul>
    </Card>
  );
}
