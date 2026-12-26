import type { Compatibility, EducationLevel, EmploymentType, ExperienceLevel, Job, RemoteStatus } from "./types";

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

export const REMOTE_LABELS: Record<RemoteStatus, string> = {
  remote: "Remote",
  hybrid: "Hybrid",
  onsite: "On site",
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

/** The pay exactly as the source states it, or null. */
export function salaryLabel(job: Pick<Job, "salary_min" | "salary_max" | "salary_currency" | "salary_period" | "salary_text">): string | null {
  const { salary_min: min, salary_max: max, salary_currency: currency, salary_period: period } = job;
  if (!currency || (min === null && max === null)) return job.salary_text;
  const number = (value: number) => value.toLocaleString("en", { maximumFractionDigits: 2 });
  const range =
    min !== null && max !== null && min !== max ? `${number(min)}–${number(max)}` : min !== null && max === null ? `from ${number(min)}` : min === null ? `up to ${number(max!)}` : number(min);
  return `${currency} ${range}${period ? ` per ${period}` : ""}`;
}

/** Says what the date is. Without a date from the source, it is the day of discovery. */
export function postedLabel(job: Pick<Job, "source_published_at" | "source_date_is_update" | "first_seen_at">, now = Date.now()): string {
  if (!job.source_published_at) return `Date not stated, found ${timeAgo(job.first_seen_at, now)}`;
  return `${job.source_date_is_update ? "Updated" : "Posted"} ${timeAgo(job.source_published_at, now)}`;
}

/** Only web addresses are ever used as a link, whatever the API returns. */
export function externalUrl(url: string | null): string | undefined {
  return url && /^https?:\/\//i.test(url) ? url : undefined;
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
  const days = Math.round(hours / 24);
  if (days < 14) return `${plural(days, "day")} ago`;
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
