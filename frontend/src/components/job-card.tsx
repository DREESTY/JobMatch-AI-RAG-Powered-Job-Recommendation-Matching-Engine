import { ArrowRight, BadgeCheck, Banknote, Building2, Check, ExternalLink, MapPin, X } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { COMPATIBILITY_LABELS, EMPLOYMENT_LABELS, externalUrl, isDirect, LEVEL_LABELS, postedLabel, REMOTE_LABELS, salaryLabel, SCOPE_LABELS, SOURCE_TYPE_LABELS, timeAgo } from "@/lib/format";
import type { Job, Recommendation } from "@/lib/types";
import { cn } from "@/lib/utils";

import { Meter } from "./meter";
import { ScoreRing } from "./score-ring";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";

export function SourceBadge({ job }: { job: Pick<Job, "source_type" | "source_name"> }) {
  if (!job.source_type) return <Badge tone="outline">{job.source_name}</Badge>;
  return isDirect(job) ? (
    <Badge tone="success" title={`Published by the employer (${SOURCE_TYPE_LABELS[job.source_type]}, through ${job.source_name})`}>
      <BadgeCheck aria-hidden /> Direct employer
    </Badge>
  ) : (
    <Badge tone="outline" title={`Found on ${job.source_name}, a third-party job board`}>
      Job board
    </Badge>
  );
}

/** Names the source and links to its listing, as the providers require. */
export function SourceLink({ job, className }: { job: Pick<Job, "source_name" | "source_url">; className?: string }) {
  const url = externalUrl(job.source_url);
  if (!url) return <>{job.source_name}</>;
  return (
    <a href={url} target="_blank" rel="noopener" className={cn("font-semibold text-foreground underline-offset-2 hover:text-primary hover:underline", className)}>
      {job.source_name}
      <span className="sr-only"> (opens the original listing)</span>
    </a>
  );
}

/** Links to the address that the source gave, unchanged. Says where it leads. */
export function ApplyButton({ job, ...props }: { job: Job } & Omit<React.ComponentProps<typeof Button>, "asChild" | "children">) {
  const url = externalUrl(job.original_application_url);
  if (!url || !job.is_active) return null;
  const place = isDirect(job) ? "at the employer" : `on ${job.source_name}`;
  return (
    <Button asChild {...props}>
      {/* The referrer is kept, so that the job board sees where visitors come from. */}
      <a href={url} target="_blank" rel="noopener" aria-label={`Apply for ${job.title} at ${job.company}, ${place}`}>
        {isDirect(job) ? "Apply" : "Apply via job board"} <ExternalLink aria-hidden />
      </a>
    </Button>
  );
}

export function CareersLink({ job, className }: { job: Pick<Job, "employer_careers_url" | "company">; className?: string }) {
  const url = externalUrl(job.employer_careers_url);
  if (!url) return null;
  return (
    <a href={url} target="_blank" rel="noopener" className={cn("font-semibold text-primary hover:underline", className)}>
      All jobs at {job.company}
    </a>
  );
}

export function JobBadges({ job }: { job: Job }) {
  const level = job.experience_level && LEVEL_LABELS[job.experience_level];
  const type = job.employment_type && EMPLOYMENT_LABELS[job.employment_type];
  return (
    <>
      <SourceBadge job={job} />
      {job.remote_status && <Badge tone="primary">{REMOTE_LABELS[job.remote_status]}</Badge>}
      {level && <Badge>{level}</Badge>}
      {type && type !== level && <Badge>{type}</Badge>}
      {job.is_graduate_program && <Badge>Graduate programme</Badge>}
      {job.remote_status === "remote" && job.remote_scope && <Badge tone={job.india_eligible ? "neutral" : "warning"}>{SCOPE_LABELS[job.remote_scope]}</Badge>}
    </>
  );
}

interface JobCardProps {
  job: Job;
  score?: number | null;
  children?: ReactNode;
}

export function JobCard({ job, score, children }: JobCardProps) {
  const salary = salaryLabel(job);
  return (
    <article className="group flex h-full min-w-0 flex-col rounded-2xl border bg-card p-5 shadow-card transition-shadow hover:shadow-lift">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-[17px] leading-snug font-bold break-words">
            <Link href={`/jobs/${job.id}`} className="hover:text-primary">
              {job.title}
            </Link>
          </h3>
          <p className="mt-1.5 flex items-center gap-1.5 text-sm text-muted-foreground">
            <Building2 className="size-3.5 shrink-0" aria-hidden />
            <span className="truncate">{job.company}</span>
          </p>
          <p className="mt-1 flex items-center gap-1.5 text-sm text-muted-foreground">
            <MapPin className="size-3.5 shrink-0" aria-hidden />
            <span className="truncate">{job.location ?? "Location not stated"}</span>
          </p>
          {salary && (
            <p className="mt-1 flex items-center gap-1.5 text-sm text-muted-foreground">
              <Banknote className="size-3.5 shrink-0" aria-hidden />
              <span className="truncate">{salary}</span>
            </p>
          )}
        </div>
        {typeof score === "number" && <ScoreRing score={score} />}
      </div>
      <div className="mt-4 flex flex-wrap gap-1.5">
        <JobBadges job={job} />
      </div>
      <div className="mt-4 flex-1">{children}</div>
      <p className="mt-4 border-t pt-3 text-[13px] text-muted-foreground">
        <SourceLink job={job} /> · {postedLabel(job)}
        {job.last_verified_at && <span className="block">Verified {timeAgo(job.last_verified_at)}</span>}
        {job.link_status === "broken" && <span className="block font-medium text-warning">The application link may no longer work</span>}
      </p>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button asChild variant="outline" size="sm" className="flex-1 group-hover:border-primary/40 group-hover:text-primary">
          <Link href={`/jobs/${job.id}`} aria-label={`View details of ${job.title} at ${job.company}`}>
            View details <ArrowRight aria-hidden />
          </Link>
        </Button>
        <ApplyButton job={job} size="sm" />
      </div>
    </article>
  );
}

export function RecommendationCard({ item }: { item: Recommendation }) {
  const shown = 4;
  const reasons = item.priorities.filter((part) => part.points > 0 && part.key !== "freshness");
  return (
    <JobCard job={item.job} score={item.score}>
      {item.skill_match_percent !== null && (
        <>
          <div className="mb-1.5 flex justify-between text-[13px] font-semibold">
            <span>Required skills</span>
            <span className="tabular-nums">{Math.round(item.skill_match_percent)}%</span>
          </div>
          <Meter value={item.skill_match_percent} label="Required skills matched" />
        </>
      )}
      <ul className="mt-3 flex flex-wrap gap-1.5" aria-label="Skills">
        {item.matched_skills.slice(0, shown).map((skill) => (
          <li key={skill}>
            <Badge tone="success">
              <Check aria-hidden /> {skill} <span className="sr-only">matched</span>
            </Badge>
          </li>
        ))}
        {item.missing_skills.slice(0, 2).map((skill) => (
          <li key={skill}>
            <Badge tone="outline">
              <X aria-hidden /> {skill} <span className="sr-only">missing</span>
            </Badge>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-[13px] text-muted-foreground">{COMPATIBILITY_LABELS[item.experience_compatibility]}</p>
      {reasons.length > 0 && (
        <p className="mt-1.5 text-[13px] text-muted-foreground">
          <span className="font-semibold text-foreground">Listed earlier because:</span> {reasons.map((part) => part.detail.replace(/^[A-Z](?![A-Z])/, (letter) => letter.toLowerCase())).join("; ")}
        </p>
      )}
      <CareersLink job={item.job} className="mt-1.5 inline-block text-[13px]" />
    </JobCard>
  );
}
