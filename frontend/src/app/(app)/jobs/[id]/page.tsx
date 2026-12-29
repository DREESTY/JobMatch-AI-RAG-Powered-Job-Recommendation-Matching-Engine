"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Building2, MapPin, SearchX, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { toast } from "sonner";

import { ApplyButton, CareersLink, JobBadges, SourceLink } from "@/components/job-card";
import { ExplanationCard } from "@/components/match/explanation-card";
import { EvidenceCard, RequirementsCard, ScoreBreakdown } from "@/components/match/match-cards";
import { ScoreRing } from "@/components/score-ring";
import { EmptyState, ErrorState, Skeleton } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { api, ApiError, errorMessage } from "@/lib/api";
import { dateLabel, eligibilityLabel, EMPLOYMENT_LABELS, isDirect, LEVEL_LABELS, matchLabel, REMOTE_LABELS, salaryLabel, SOURCE_TYPE_LABELS, timeAgo, yearsLabel } from "@/lib/format";
import { useInvalidateMatches, useMe } from "@/lib/queries";
import type { JobDetail, MatchAnalysis } from "@/lib/types";

export default function JobPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const me = useMe();
  const guest = !me.data;
  const analysis = useQuery({
    queryKey: ["analysis", id],
    enabled: !guest,
    queryFn: () => api<MatchAnalysis>(`/recommendations/${encodeURIComponent(id)}`),
  });
  const needsProfile = analysis.error instanceof ApiError && analysis.error.code === "profile_required";
  // Without an account or profile there is no analysis, but the posting can be shown.
  const postingOnly = guest || needsProfile;
  const posting = useQuery({
    queryKey: ["jobs", "detail", id],
    queryFn: () => api<JobDetail>(`/jobs/${encodeURIComponent(id)}`),
    enabled: postingOnly,
  });
  const job = analysis.data?.job ?? posting.data;
  const error = postingOnly ? posting.error : analysis.error;

  return (
    <>
      <title>{`${job?.title ?? "Job"} · JobMatch AI`}</title>
      <Button variant="ghost" size="sm" className="mb-4 -ml-3 text-muted-foreground" onClick={() => (window.history.length > 1 ? router.back() : router.push("/jobs"))}>
        <ArrowLeft aria-hidden /> Back
      </Button>
      {error instanceof ApiError && [404, 422].includes(error.status) ? (
        <EmptyState
          icon={SearchX}
          title="This job is not available"
          action={
            <Button asChild>
              <Link href="/jobs">Find other jobs</Link>
            </Button>
          }
        >
          It may have been deleted, or it belongs to another account.
        </EmptyState>
      ) : error ? (
        <ErrorState error={error} onRetry={() => (postingOnly ? posting : analysis).refetch()} />
      ) : !job ? (
        <div role="status" aria-label="Loading" className="space-y-5">
          <Skeleton className="h-44" />
          <Skeleton className="h-96" />
        </div>
      ) : (
        <div className="space-y-5">
          {!job.is_active && <ClosedNotice job={job} />}
          <JobHeader job={job} score={analysis.data?.match.score} />
          <ListingFacts job={job} />
          {analysis.data ? (
            <Analysis data={analysis.data} />
          ) : (
            <EmptyState
              icon={Upload}
              title="See how well this job fits you"
              action={
                <Button asChild>
                  {guest ? <Link href={`/login?next=${encodeURIComponent(`/jobs/${id}`)}`}>Log in to compare</Link> : <Link href="/profile">Upload resume</Link>}
                </Button>
              }
            >
              Add your resume to get a match score, your matching and missing skills, and suggestions for this job.
            </EmptyState>
          )}
          <Card>
            <CardHeader title="Job description" />
            <div className="max-w-3xl text-[15px] leading-relaxed whitespace-pre-line break-words">{job.description}</div>
            {job.description_is_excerpt && (
              <p className="mt-5 text-sm text-muted-foreground">
                {job.source_name} only provides the beginning of this description. Read the full text there: <SourceLink job={job} />
              </p>
            )}
          </Card>
        </div>
      )}
    </>
  );
}

function JobHeader({ job, score }: { job: JobDetail; score?: number }) {
  const router = useRouter();
  const invalidate = useInvalidateMatches();
  const remove = useMutation({
    mutationFn: () => api(`/jobs/${job.id}`, { method: "DELETE" }),
    onSuccess: async () => {
      toast.success("Job deleted");
      router.replace("/jobs");
      await invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  const years = yearsLabel(job);
  return (
    <Card className="flex flex-col-reverse gap-6 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <h1 className="text-2xl font-extrabold sm:text-3xl">{job.title}</h1>
        <p className="mt-2.5 flex flex-wrap gap-x-5 gap-y-1 text-[15px] text-muted-foreground">
          <span className="flex items-center gap-1.5">
            <Building2 className="size-4" aria-hidden /> {job.company}
          </span>
          <span className="flex items-center gap-1.5">
            <MapPin className="size-4" aria-hidden /> {job.location ?? "Location not stated"}
          </span>
        </p>
        <div className="mt-4 flex flex-wrap gap-1.5">
          <JobBadges job={job} />
          {years && <Badge>{years}</Badge>}
          <Badge>{job.category}</Badge>
        </div>
        {(job.original_application_url || job.is_owner) && (
          <div className="mt-5 flex flex-wrap gap-2">
            <ApplyButton job={job} />
            {job.is_owner && (
              <ConfirmDialog
                title="Delete this job?"
                description="The job and its match results are removed from your catalogue. This cannot be undone."
                confirmLabel="Delete job"
                onConfirm={() => remove.mutate()}
                trigger={
                  <Button variant="outline" loading={remove.isPending}>
                    <Trash2 aria-hidden /> Delete
                  </Button>
                }
              />
            )}
          </div>
        )}
        <ApplicationNote job={job} />
      </div>
      {score !== undefined && (
        <div className="flex items-center gap-4 sm:flex-col sm:gap-2 sm:pr-3">
          <ScoreRing score={score} size={116} />
          <p className="font-bold">{matchLabel(score)}</p>
        </div>
      )}
    </Card>
  );
}

/** Where an application happens. Nothing is ever submitted from here. */
function ApplicationNote({ job }: { job: JobDetail }) {
  if (!job.source_type || !job.is_active) return null;
  return (
    <div className="mt-4 max-w-xl space-y-1 text-[13px] leading-relaxed text-muted-foreground">
      <p>
        {isDirect(job)
          ? `You apply on the employer's own page, which runs on ${job.source_name}. The employer may ask you to register there.`
          : `This link leads to ${job.source_name}, a third-party job board. It may ask you to register before it forwards you to the employer.`}{" "}
        JobMatch AI does not send applications or your resume.
      </p>
      {job.link_status === "broken" && <p className="font-medium text-warning">This link did not work when it was last checked. Look for the job on the employer&apos;s careers page.</p>}
      <CareersLink job={job} />
    </div>
  );
}

const CLOSED_REASONS = {
  expired: "The expiry date of this listing has passed.",
  closed: "The source has closed this listing.",
  stale: "The source has not confirmed this listing for some time.",
};

function ClosedNotice({ job }: { job: JobDetail }) {
  return (
    <p role="status" className="rounded-2xl border border-danger/30 bg-danger-soft px-5 py-4 text-sm font-medium">
      <strong>This vacancy is no longer available.</strong> {job.inactive_reason && CLOSED_REASONS[job.inactive_reason]}
    </p>
  );
}

/** What the source says, and when. Unknown values are named as such. */
function ListingFacts({ job }: { job: JobDetail }) {
  const others = job.sources.filter((source) => source.is_active && source.source_url !== job.source_url);
  const facts: [string, React.ReactNode][] = [
    ["Source", <SourceLink key="source" job={job} />],
    ["Published by", job.source_type ? SOURCE_TYPE_LABELS[job.source_type] : "Added by you"],
    ["Open to candidates in India", eligibilityLabel(job)],
    ["Department", job.department ?? "Not stated"],
    [job.source_date_is_update ? "Updated by the source" : "Published", job.source_published_at ? dateLabel(job.source_published_at) : "Not stated"],
    ["Discovered here", dateLabel(job.first_seen_at)],
    ["Last verified", job.last_verified_at ? timeAgo(job.last_verified_at) : "Not verified"],
    ["Salary", salaryLabel(job) ?? "Not stated"],
    ["Work mode", job.remote_status ? REMOTE_LABELS[job.remote_status] : "Not stated"],
    ["Employment type", job.employment_type ? EMPLOYMENT_LABELS[job.employment_type] : "Not stated"],
    ["Experience", [job.experience_level && LEVEL_LABELS[job.experience_level], job.is_graduate_program && "graduate programme", yearsLabel(job)].filter(Boolean).join(", ") || "Not stated"],
  ];
  return (
    <Card>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-5 lg:grid-cols-4">
        {facts.map(([label, value]) => (
          <div key={label} className="min-w-0">
            <dt className="text-[13px] text-muted-foreground">{label}</dt>
            <dd className="mt-0.5 text-sm font-semibold break-words">{value}</dd>
          </div>
        ))}
      </dl>
      {others.length > 0 && (
        <p className="mt-5 border-t pt-4 text-sm text-muted-foreground">
          Also listed on{" "}
          {others.map((source, index) => (
            <span key={source.source_url}>
              {index > 0 && ", "}
              <SourceLink job={source} />
            </span>
          ))}
        </p>
      )}
    </Card>
  );
}

function Analysis({ data }: { data: MatchAnalysis }) {
  const queryClient = useQueryClient();
  const explain = useMutation({
    mutationFn: (refresh: boolean) =>
      api<MatchAnalysis>("/analysis/match", { method: "POST", json: { job_id: data.job.id, refresh } }),
    onSuccess: (result) => queryClient.setQueryData(["analysis", String(data.job.id)], result),
    onError: (error) => toast.error(errorMessage(error)),
  });
  return (
    <>
      <ExplanationCard explanation={data.explanation} llmAvailable={data.llm_available} busy={explain.isPending} onGenerate={(refresh) => explain.mutate(refresh)} />
      <div className="grid gap-5 lg:grid-cols-2">
        <RequirementsCard match={data.match} />
        <ScoreBreakdown match={data.match} />
      </div>
      <EvidenceCard evidence={data.evidence} />
    </>
  );
}
