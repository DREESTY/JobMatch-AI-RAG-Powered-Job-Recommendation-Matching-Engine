import { ArrowRight, Building2, Check, MapPin, X } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { COMPATIBILITY_LABELS, EMPLOYMENT_LABELS, LEVEL_LABELS } from "@/lib/format";
import type { Job, Recommendation } from "@/lib/types";

import { Meter } from "./meter";
import { ScoreRing } from "./score-ring";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";

export function SourceBadge({ job }: { job: Pick<Job, "is_synthetic" | "source"> }) {
  return job.is_synthetic ? (
    <Badge tone="warning" title="Generated for demonstration. This is not a real vacancy.">
      Demo listing
    </Badge>
  ) : (
    <Badge tone="outline">{job.source}</Badge>
  );
}

interface JobCardProps {
  job: Job;
  score?: number | null;
  children?: ReactNode;
}

export function JobCard({ job, score, children }: JobCardProps) {
  return (
    <article className="group flex h-full flex-col rounded-2xl border bg-card p-5 shadow-card transition-shadow hover:shadow-lift">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-[17px] leading-snug font-bold">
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
            <span className="truncate">{job.location}</span>
          </p>
        </div>
        {typeof score === "number" && <ScoreRing score={score} />}
      </div>
      <div className="mt-4 flex flex-wrap gap-1.5">
        <Badge>{LEVEL_LABELS[job.experience_level]}</Badge>
        {job.employment_type !== "internship" && <Badge>{EMPLOYMENT_LABELS[job.employment_type]}</Badge>}
        <SourceBadge job={job} />
      </div>
      <div className="mt-4 flex-1">{children}</div>
      <Button asChild variant="outline" size="sm" className="mt-5 w-full group-hover:border-primary/40 group-hover:text-primary">
        <Link href={`/jobs/${job.id}`} aria-label={`View details of ${job.title} at ${job.company}`}>
          View details <ArrowRight aria-hidden />
        </Link>
      </Button>
    </article>
  );
}

export function RecommendationCard({ item }: { item: Recommendation }) {
  const shown = 4;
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
    </JobCard>
  );
}
