"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Building2, ExternalLink, MapPin, SearchX, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { toast } from "sonner";

import { SourceBadge } from "@/components/job-card";
import { ExplanationCard } from "@/components/match/explanation-card";
import { EvidenceCard, RequirementsCard, ScoreBreakdown } from "@/components/match/match-cards";
import { ScoreRing } from "@/components/score-ring";
import { EmptyState, ErrorState, Skeleton } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { api, ApiError, errorMessage } from "@/lib/api";
import { EMPLOYMENT_LABELS, LEVEL_LABELS, matchLabel, yearsLabel } from "@/lib/format";
import { useInvalidateMatches } from "@/lib/queries";
import type { JobDetail, MatchAnalysis } from "@/lib/types";

export default function JobPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const analysis = useQuery({
    queryKey: ["analysis", id],
    queryFn: () => api<MatchAnalysis>(`/recommendations/${encodeURIComponent(id)}`),
  });
  const needsProfile = analysis.error instanceof ApiError && analysis.error.code === "profile_required";
  // Without a profile there is no analysis, but the posting itself can still be shown.
  const posting = useQuery({
    queryKey: ["jobs", "detail", id],
    queryFn: () => api<JobDetail>(`/jobs/${encodeURIComponent(id)}`),
    enabled: needsProfile,
  });
  const job = analysis.data?.job ?? posting.data;
  const error = needsProfile ? posting.error : analysis.error;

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
        <ErrorState error={error} onRetry={() => (needsProfile ? posting : analysis).refetch()} />
      ) : !job ? (
        <div role="status" aria-label="Loading" className="space-y-5">
          <Skeleton className="h-44" />
          <Skeleton className="h-96" />
        </div>
      ) : (
        <div className="space-y-5">
          <JobHeader job={job} score={analysis.data?.match.score} />
          {analysis.data ? (
            <Analysis data={analysis.data} />
          ) : (
            <EmptyState
              icon={Upload}
              title="See how well this job fits you"
              action={
                <Button asChild>
                  <Link href="/profile">Upload resume</Link>
                </Button>
              }
            >
              Add your resume to get a match score, your matching and missing skills, and suggestions for this job.
            </EmptyState>
          )}
          <Card>
            <CardHeader title="Job description" />
            <div className="max-w-3xl text-[15px] leading-relaxed whitespace-pre-line">{job.description}</div>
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
            <MapPin className="size-4" aria-hidden /> {job.location}
          </span>
        </p>
        <div className="mt-4 flex flex-wrap gap-1.5">
          <Badge>{LEVEL_LABELS[job.experience_level]}</Badge>
          {job.employment_type !== "internship" && <Badge>{EMPLOYMENT_LABELS[job.employment_type]}</Badge>}
          {years && <Badge>{years}</Badge>}
          <Badge>{job.category}</Badge>
          <SourceBadge job={job} />
        </div>
        {job.is_synthetic && <p className="mt-3 text-[13px] text-muted-foreground">Synthetic demo data. This is not a real vacancy and you cannot apply for it.</p>}
        {(job.source_url || job.is_owner) && (
          <div className="mt-5 flex flex-wrap gap-2">
            {job.source_url && (
              <Button asChild>
                <a href={job.source_url} target="_blank" rel="noopener noreferrer">
                  Open original posting <ExternalLink aria-hidden />
                </a>
              </Button>
            )}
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
