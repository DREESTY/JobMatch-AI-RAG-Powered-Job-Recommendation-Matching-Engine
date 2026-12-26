/** Mirrors the Pydantic schemas in backend/app/schemas. */

export const EXPERIENCE_LEVELS = ["intern", "entry", "mid", "senior", "lead"] as const;
export const EMPLOYMENT_TYPES = [
  "full_time",
  "part_time",
  "contract",
  "internship",
  "temporary",
] as const;
export const EDUCATION_LEVELS = ["none", "diploma", "bachelor", "master", "phd"] as const;

export type RemoteStatus = "remote" | "hybrid" | "onsite";
export type ExperienceLevel = (typeof EXPERIENCE_LEVELS)[number];
export type EmploymentType = (typeof EMPLOYMENT_TYPES)[number];
export type EducationLevel = (typeof EDUCATION_LEVELS)[number];

export interface User {
  id: number;
  name: string;
  email: string;
  is_admin: boolean;
  created_at: string;
}

export interface EducationItem {
  degree: string;
  institution: string;
  level: EducationLevel;
  year: string;
}

export interface ExperienceItem {
  title: string;
  company: string;
  period: string;
  description: string;
}

export interface ProjectItem {
  name: string;
  description: string;
}

export interface ProfileUpdate {
  headline: string;
  summary: string;
  phone: string;
  skills: string[];
  education: EducationItem[];
  experience: ExperienceItem[];
  projects: ProjectItem[];
  certifications: string[];
  years_experience: number;
  experience_level: ExperienceLevel;
  preferred_roles: string[];
  preferred_locations: string[];
  open_to_remote: boolean;
}

export interface Profile extends ProfileUpdate {
  name: string;
  email: string;
  skills_by_category: Record<string, string[]>;
  resume_filename: string | null;
  resume_uploaded_at: string | null;
  updated_at: string;
  is_matchable: boolean;
}

export interface ResumeUpload {
  profile: Profile;
  detected_sections: string[];
  warnings: string[];
}

export interface Job {
  id: number;
  title: string;
  company: string;
  /** Null values are not stated by the source. */
  location: string | null;
  countries: string[];
  remote_status: RemoteStatus | null;
  category: string;
  experience_level: ExperienceLevel | null;
  employment_type: EmploymentType | null;
  min_years: number | null;
  max_years: number | null;
  required_skills: string[];
  preferred_skills: string[];
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  salary_period: string | null;
  salary_text: string | null;
  source_name: string;
  external_job_id: string | null;
  source_url: string | null;
  original_application_url: string | null;
  source_published_at: string | null;
  /** The source only says when the listing was last changed. */
  source_date_is_update: boolean;
  first_seen_at: string;
  last_seen_at: string;
  last_verified_at: string | null;
  expires_at: string | null;
  is_active: boolean;
  is_demo: boolean;
}

export interface JobListing {
  source_name: string;
  source_url: string;
  application_url: string;
  published_at: string | null;
  date_is_update: boolean;
  last_verified_at: string;
  is_active: boolean;
}

export interface JobDetail extends Job {
  description: string;
  description_is_excerpt: boolean;
  inactive_reason: "expired" | "closed" | "stale" | null;
  sources: JobListing[];
  education_level: EducationLevel;
  education_requirement: string;
  is_owner: boolean;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface JobFacets {
  categories: string[];
  locations: string[];
  countries: string[];
  sources: string[];
}

export type ProviderStatus = "operational" | "awaiting_configuration" | "not_synchronised" | "failing" | "disabled";

export interface JobSourceInfo {
  key: string;
  name: string;
  homepage: string;
  coverage: string;
  status: ProviderStatus;
  supports_live_search: boolean;
  active_jobs: number;
  last_success_at: string | null;
}

export interface SyncStatus {
  running: boolean;
  last_success_at: string | null;
  active_jobs: number;
  sources: JobSourceInfo[];
}

export interface NamedCount {
  name: string;
  count: number;
}

export interface CatalogueStatistics {
  active_jobs: number;
  new_last_24_hours: number;
  new_last_7_days: number;
  remote_jobs: number;
  demo_jobs: number;
  by_category: NamedCount[];
  by_country: NamedCount[];
  by_source: NamedCount[];
}

export interface LiveSearchResult {
  sources: { name: string; status: "searched" | "recently_searched" | "failed" | "unavailable"; found: number; new: number }[];
  found: number;
  new: number;
}

export interface SyncRun {
  id: number;
  provider: string;
  trigger: string;
  query: string | null;
  status: "running" | "success" | "partial" | "failed";
  started_at: string;
  finished_at: string | null;
  requests: number;
  fetched: number;
  created: number;
  updated: number;
  unchanged: number;
  duplicates: number;
  invalid: number;
  deactivated: number;
  error_kind: string | null;
  error: string | null;
}

export interface ProviderAdmin extends JobSourceInfo {
  enabled: boolean;
  configured: boolean;
  missing_settings: string[];
  documentation: string;
  terms: string;
  sync_interval_hours: number;
  running: boolean;
  overdue: boolean;
  next_sync_at: string | null;
  consecutive_failures: number;
  inactive_jobs: number;
  last_run: SyncRun | null;
}

export interface SearchInterpretation {
  skills: string[];
  experience_level: ExperienceLevel | null;
  employment_type: EmploymentType | null;
  location: string | null;
  remote: boolean;
  /** Explains which inferred conditions were dropped, if any. */
  relaxation: string | null;
}

export interface SearchHit {
  job: Job;
  relevance: number;
  matched_query_skills: string[];
  match_score: number | null;
}

export interface SearchResponse extends Page<SearchHit> {
  interpretation: SearchInterpretation;
}

export interface IngestResult {
  created: number;
  duplicates: number;
  errors: { row: number; message: string }[];
  indexed_jobs: number;
}

export interface ScoreComponent {
  key: string;
  label: string;
  score: number;
  weight: number;
  detail: string;
}

export interface SkillMatch {
  skill: string;
  status: "matched" | "related" | "missing";
  importance: "required" | "preferred";
  via: string | null;
  demonstrated: boolean;
}

export type Compatibility = "strong" | "partial" | "weak" | "not_specified";

export interface MatchResult {
  score: number;
  components: ScoreComponent[];
  skills: SkillMatch[];
  skill_match_percent: number | null;
  experience_compatibility: Compatibility;
  experience_detail: string;
  education_compatibility: "meets" | "below" | "not_specified";
  education_detail: string;
  semantic_similarity: number;
}

export interface Recommendation {
  job: Job;
  score: number;
  skill_match_percent: number | null;
  experience_compatibility: Compatibility;
  matched_skills: string[];
  missing_skills: string[];
  created_at: string;
}

export interface RecommendationPage extends Page<Recommendation> {
  generated_at: string | null;
  is_stale: boolean;
}

export interface GenerateResult {
  generated: number;
  jobs_considered: number;
  top_score: number | null;
  generated_at: string;
}

export interface Explanation {
  summary: string;
  strengths: string[];
  concerns: string[];
  suggestions: string[];
  evidence: { source: "resume" | "job"; quote: string }[];
  generated_by: "llm" | "rules";
  model: string | null;
  notice: string | null;
}

export interface MatchAnalysis {
  job: JobDetail;
  match: MatchResult;
  evidence: {
    resume_section: string;
    resume_text: string;
    job_text: string;
    similarity: number;
  }[];
  explanation: Explanation;
  llm_available: boolean;
}

export interface SkillGap {
  skill: string;
  category: string;
  required_in: number;
  preferred_in: number;
  related_skills: string[];
  average_score_gain: number;
  recommendation: string;
  example_jobs: Job[];
}

export interface SkillGapReport {
  jobs_analysed: number;
  possessed: { skill: string; category: string; demanded_in: number; demonstrated: boolean }[];
  missing_required: SkillGap[];
  missing_preferred: SkillGap[];
  top_opportunities: SkillGap[];
  coverage: { category: string; demanded: number; possessed: number }[];
  profile_suggestions: string[];
}

export interface Dashboard {
  catalogue: CatalogueStatistics;
  recommended_jobs: number;
  average_score: number | null;
  has_profile: boolean;
  is_stale: boolean;
  generated_at: string | null;
  experience_level: ExperienceLevel | null;
  top_matched_skills: { skill: string; count: number }[];
  top_missing_skills: { skill: string; count: number }[];
  by_category: { category: string; count: number; average_score: number }[];
  score_distribution: { label: string; count: number }[];
  recent_matches: Recommendation[];
}

export const WEIGHT_KEYS = [
  "semantic",
  "required_skills",
  "preferred_skills",
  "experience",
  "education",
  "location",
  "level",
] as const;
export type RankingWeights = Record<(typeof WEIGHT_KEYS)[number], number>;

export interface UserSettings {
  ai_explanations_enabled: boolean;
  ranking_weights: RankingWeights;
  uses_default_weights: boolean;
  llm_available: boolean;
}
