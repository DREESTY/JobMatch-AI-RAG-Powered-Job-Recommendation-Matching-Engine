import type { Compatibility, EducationLevel, EmploymentType, ExperienceLevel, Job, RemoteScope, RemoteStatus, SourceType } from "./types";

export const LEVEL_LABELS: Record<ExperienceLevel, string> = {
  intern: "Internship",
  entry: "Entry level",
  junior: "Junior",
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

export const SCOPE_LABELS: Record<RemoteScope, string> = {
  worldwide: "Open worldwide",
  home: "Open to India",
  countries: "Open to certain countries",
  unknown: "Eligibility not stated",
};

export const SOURCE_TYPE_LABELS: Record<SourceType, string> = {
  DIRECT_EMPLOYER: "Employer's website",
  ATS_EMPLOYER: "Employer's job board",
  JOB_AGGREGATOR: "Job board",
};

export const isDirect = (job: { source_type: SourceType | null }) => job.source_type === "DIRECT_EMPLOYER" || job.source_type === "ATS_EMPLOYER";

/** Whether somebody in India can take the job, in words. */
export function eligibilityLabel(job: Pick<Job, "remote_status" | "remote_scope" | "india_eligible" | "countries">): string {
  if (job.india_eligible === null) return job.remote_status === "remote" ? "Not stated by the listing" : "Country not stated";
  if (!job.india_eligible) return "Not open to candidates in India";
  if (job.remote_status !== "remote") return "Workplace in India";
  return { worldwide: "Yes, open worldwide", home: "Yes, open to India", countries: `Yes, India is one of ${job.countries.length || "several"} countries`, unknown: "Not stated by the listing" }[job.remote_scope ?? "unknown"];
}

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

export function dateTimeLabel(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** "2 years 3 months" */
export function durationLabel(months: number): string {
  const parts = [months >= 12 && plural(Math.floor(months / 12), "year"), months % 12 > 0 && plural(months % 12, "month")];
  return parts.filter(Boolean).join(" ") || "none";
}

/** Null if the server will accept the password. */
export function passwordProblem(password: string): string | null {
  if (password.length < 8) return "Use at least 8 characters.";
  if (/^\p{L}+$/u.test(password) || !/\p{L}/u.test(password)) return "Use letters together with digits or symbols.";
  return null;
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
