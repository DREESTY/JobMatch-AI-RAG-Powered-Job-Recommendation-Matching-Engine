import type { Compatibility, EducationLevel, EmploymentType, ExperienceLevel, Job } from "./types";

export const LEVEL_LABELS: Record<ExperienceLevel, string> = {
  intern: "Internship",
  entry: "Entry level",
  mid: "Mid level",
  senior: "Senior",
  lead: "Lead",
};

export const EMPLOYMENT_LABELS: Record<EmploymentType, string> = {
  full_time: "Full-time",
  part_time: "Part-time",
  contract: "Contract",
  internship: "Internship",
  temporary: "Temporary",
};

export const EDUCATION_LABELS: Record<EducationLevel, string> = {
  none: "Not a degree",
  diploma: "Diploma",
  bachelor: "Bachelor's",
  master: "Master's",
  phd: "PhD",
};

export const COMPATIBILITY_LABELS: Record<Compatibility, string> = {
  strong: "Experience fits",
  partial: "Experience partly fits",
  weak: "Less experience than asked",
  not_specified: "Experience not stated",
};

export function yearsLabel(job: Pick<Job, "min_years" | "max_years">): string | null {
  if (job.min_years === null) return null;
  if (job.max_years === null) return `${job.min_years}+ years`;
  return `${job.min_years}–${job.max_years} years`;
}

export function dateLabel(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

export function timeAgo(iso: string, now = Date.now()): string {
  const minutes = Math.round((now - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return dateLabel(iso);
}

export function matchLabel(score: number): "Strong match" | "Good match" | "Partial match" | "Weak match" {
  if (score >= 75) return "Strong match";
  if (score >= 60) return "Good match";
  if (score >= 45) return "Partial match";
  return "Weak match";
}

export function plural(count: number, singular: string, pluralForm = `${singular}s`): string {
  return `${count.toLocaleString("en")} ${count === 1 ? singular : pluralForm}`;
}
