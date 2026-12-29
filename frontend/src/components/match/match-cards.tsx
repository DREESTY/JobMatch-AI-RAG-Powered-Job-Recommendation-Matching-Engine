import { CircleCheck, CircleDashed, CircleX, type LucideIcon } from "lucide-react";

import type { MatchAnalysis, MatchResult, SkillMatch } from "@/lib/types";

import { Meter } from "../meter";
import { Badge } from "../ui/badge";
import { Card, CardHeader } from "../ui/card";

const STATUS: Record<SkillMatch["status"], { icon: LucideIcon; label: string; className: string }> = {
  matched: { icon: CircleCheck, label: "You have it", className: "text-success" },
  related: { icon: CircleDashed, label: "Related", className: "text-warning" },
  missing: { icon: CircleX, label: "Not found", className: "text-danger" },
};

function note(skill: SkillMatch): string {
  if (skill.status === "related") return `You know ${skill.via}`;
  if (skill.status === "missing") return "Not in your profile";
  if (skill.via) return `Shown by ${skill.via}`;
  return skill.demonstrated ? "Used in your experience or projects" : "Listed, but not shown in your experience";
}

/** The job's skill requirements next to what the candidate offers. */
export function RequirementsCard({ match }: { match: MatchResult }) {
  const groups = (["required", "preferred"] as const)
    .map((importance) => ({ importance, skills: match.skills.filter((skill) => skill.importance === importance) }))
    .filter((group) => group.skills.length);
  return (
    <Card>
      <CardHeader title="Your skills against the job" description="What the job asks for, and what your profile shows" />
      {groups.length === 0 && <p className="text-sm text-muted-foreground">This posting does not name specific skills.</p>}
      <div className="space-y-6">
        {groups.map(({ importance, skills }) => {
          const matched = skills.filter((skill) => skill.status === "matched").length;
          const title = importance === "required" ? "Required" : "Preferred";
          return (
            <section key={importance} aria-label={`${title} skills`}>
              <div className="mb-2 flex justify-between text-sm font-bold">
                <h3>{title}</h3>
                <span className="tabular-nums">
                  {matched} of {skills.length}
                </span>
              </div>
              <Meter value={(matched / skills.length) * 100} label={`${title} skills matched`} />
              <ul className="mt-2 divide-y">
                {skills.map((skill) => {
                  const { icon: Icon, label, className } = STATUS[skill.status];
                  return (
                    <li key={skill.skill} className="flex items-center gap-3 py-2.5 text-sm">
                      <Icon className={`size-[18px] shrink-0 ${className}`} aria-hidden />
                      <span className="min-w-0 flex-1">
                        <span className="font-semibold">{skill.skill}</span>
                        <span className="block text-[13px] text-muted-foreground">{note(skill)}</span>
                      </span>
                      <span className={`text-[13px] font-semibold ${className}`}>{label}</span>
                    </li>
                  );
                })}
              </ul>
            </section>
          );
        })}
      </div>
    </Card>
  );
}

const EXPERIENCE_TONE = { strong: "success", partial: "warning", weak: "danger", not_specified: "neutral" } as const;
const EXPERIENCE_TEXT = { strong: "Fits", partial: "Partly fits", weak: "Below", not_specified: "Not stated" } as const;
const EDUCATION_TONE = { meets: "success", below: "warning", not_specified: "neutral" } as const;
const EDUCATION_TEXT = { meets: "Meets", below: "Below", not_specified: "Not stated" } as const;

export function ScoreBreakdown({ match }: { match: MatchResult }) {
  return (
    <Card>
      <CardHeader title="How the score is made" description="Each part counts by its weight. Parts the job does not mention are left out." />
      <ul className="space-y-4">
        {match.components.map((component) => (
          <li key={component.key}>
            <div className="mb-1.5 flex items-baseline justify-between gap-3 text-sm">
              <span className="font-semibold">
                {component.label} <span className="font-medium text-muted-foreground">· weight {Math.round(component.weight * 100)}%</span>
              </span>
              <span className="font-bold tabular-nums">{Math.round(component.score)}</span>
            </div>
            <Meter value={component.score} label={component.label} />
            <p className="mt-1.5 text-[13px] text-muted-foreground">{component.detail}</p>
          </li>
        ))}
      </ul>
      {match.priorities.length > 0 && (
        <section className="mt-6 border-t pt-5 text-sm">
          <h3 className="font-bold">Order of your recommendations</h3>
          <p className="mt-0.5 text-[13px] text-muted-foreground">These points only move the job up the list. They are not part of the score.</p>
          <ul className="mt-3 space-y-2">
            {match.priorities.map((part) => (
              <li key={part.key} className="flex items-baseline justify-between gap-4">
                <span>
                  <span className="font-semibold">{part.label}</span> <span className="text-muted-foreground">{part.detail}</span>
                </span>
                <span className="shrink-0 font-bold tabular-nums">
                  +{part.points} <span className="font-medium text-muted-foreground">of {part.maximum}</span>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <dl className="mt-6 space-y-3 border-t pt-5 text-sm">
        <div className="flex items-start justify-between gap-4">
          <div>
            <dt className="font-bold">Experience</dt>
            <dd className="text-muted-foreground">{match.experience_detail}</dd>
          </div>
          <dd>
            <Badge tone={EXPERIENCE_TONE[match.experience_compatibility]}>{EXPERIENCE_TEXT[match.experience_compatibility]}</Badge>
          </dd>
        </div>
        <div className="flex items-start justify-between gap-4">
          <div>
            <dt className="font-bold">Education</dt>
            <dd className="text-muted-foreground">{match.education_detail}</dd>
          </div>
          <dd>
            <Badge tone={EDUCATION_TONE[match.education_compatibility]}>{EDUCATION_TEXT[match.education_compatibility]}</Badge>
          </dd>
        </div>
      </dl>
    </Card>
  );
}

export function EvidenceCard({ evidence }: { evidence: MatchAnalysis["evidence"] }) {
  return (
    <Card>
      <CardHeader title="Evidence from your resume" description="Lines from your profile next to the most similar lines in the job description" />
      {evidence.length === 0 ? (
        <p className="text-sm text-muted-foreground">No line in your experience or projects is close to this job description.</p>
      ) : (
        <ul className="divide-y">
          {evidence.map((item) => (
            <li key={item.resume_text} className="grid gap-x-8 gap-y-3 py-4 first:pt-0 last:pb-0 md:grid-cols-[1fr_1fr_auto]">
              <div>
                <p className="mb-1 text-[13px] font-bold text-primary first-letter:uppercase">Your {item.resume_section}</p>
                <p className="text-sm leading-relaxed">{item.resume_text}</p>
              </div>
              <div>
                <p className="mb-1 text-[13px] font-bold text-muted-foreground">The job</p>
                <p className="text-sm leading-relaxed">{item.job_text}</p>
              </div>
              <p className="text-[13px] text-muted-foreground md:text-right" title="Cosine similarity of the two texts. Not a probability.">
                Similarity <span className="font-bold text-foreground tabular-nums">{item.similarity.toFixed(2)}</span>
              </p>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
