"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { type FormEvent, type ReactNode, useState } from "react";
import { toast } from "sonner";

import { api, errorMessage } from "@/lib/api";
import { durationLabel, EDUCATION_LABELS, EMPLOYMENT_LABELS, LEVEL_LABELS } from "@/lib/format";
import { useInvalidateMatches } from "@/lib/queries";
import { type Confidence, EDUCATION_LEVELS, type EducationLevel, EMPLOYMENT_TYPES, EXPERIENCE_LEVELS, type ExperienceKind, type ExperienceLevel, type Profile, type ProfileUpdate } from "@/lib/types";

import { TagInput } from "./tag-input";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Card, CardHeader } from "./ui/card";
import { Field, Input, Select, Textarea } from "./ui/field";
import { Switch } from "./ui/switch";

function toDraft(profile: Profile): ProfileUpdate {
  const { headline, summary, phone, skills, education, experience, projects, certifications } = profile;
  const { years_experience, experience_level, preferred_roles, preferred_locations, open_to_remote, preferred_job_types, strict_experience } = profile;
  return {
    headline, summary, phone, skills, education, experience, projects, certifications,
    years_experience, experience_level, preferred_roles, preferred_locations, open_to_remote, preferred_job_types, strict_experience,
  };
}

export function ProfileForm({ profile }: { profile: Profile }) {
  const queryClient = useQueryClient();
  const invalidate = useInvalidateMatches();
  const confidence = profile.extraction_confidence;
  const [saved] = useState(() => toDraft(profile));
  const [draft, setDraft] = useState(saved);
  const set = (changes: Partial<ProfileUpdate>) => setDraft((current) => ({ ...current, ...changes }));
  const dirty = JSON.stringify(draft) !== JSON.stringify(saved);

  const save = useMutation({
    mutationFn: () => api<Profile>("/resume/profile", { method: "PUT", json: draft }),
    onSuccess: async (updated) => {
      queryClient.setQueryData(["profile"], updated);
      toast.success("Profile saved");
      await invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    save.mutate();
  };

  return (
    <form onSubmit={submit} className="space-y-5">
      <Card>
        <CardHeader title="Job preferences" description="Used for retrieval and the location part of your scores" />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Preferred roles" hint="Press Enter after each one.">
            {(field) => <TagInput {...field} values={draft.preferred_roles} onChange={(preferred_roles) => set({ preferred_roles })} placeholder="Data analyst" />}
          </Field>
          <Field label="Preferred locations" hint="Cities or countries.">
            {(field) => <TagInput {...field} values={draft.preferred_locations} onChange={(preferred_locations) => set({ preferred_locations })} placeholder="Bengaluru" />}
          </Field>
          <Field label="Experience level">
            {(field) => (
              <Select {...field} value={draft.experience_level} onChange={(event) => set({ experience_level: event.target.value as ExperienceLevel })}>
                {EXPERIENCE_LEVELS.map((level) => (
                  <option key={level} value={level}>
                    {LEVEL_LABELS[level]}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Years of experience" hint={experienceHint(profile)}>
            {(field) => <Input {...field} type="number" min={0} max={60} step={0.1} required value={Number.isNaN(draft.years_experience) ? "" : draft.years_experience} onChange={(event) => set({ years_experience: event.target.valueAsNumber })} />}
          </Field>
          <label className="flex items-center gap-3 text-sm font-semibold sm:col-span-2">
            <Switch checked={draft.open_to_remote} onCheckedChange={(open_to_remote) => set({ open_to_remote })} />
            Open to remote work
          </label>
          <fieldset className="sm:col-span-2">
            <legend className="mb-2 text-[13px] font-semibold">Kinds of employment you look for</legend>
            <div className="flex flex-wrap gap-x-5 gap-y-2">
              {EMPLOYMENT_TYPES.map((type) => (
                <label key={type} className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    className="size-4 accent-primary"
                    checked={draft.preferred_job_types.includes(type)}
                    onChange={(event) => set({ preferred_job_types: EMPLOYMENT_TYPES.filter((other) => (other === type ? event.target.checked : draft.preferred_job_types.includes(other))) })}
                  />
                  {EMPLOYMENT_LABELS[type]}
                </label>
              ))}
            </div>
          </fieldset>
          <label className="flex items-start gap-3 text-sm sm:col-span-2">
            <Switch checked={draft.strict_experience} onCheckedChange={(strict_experience) => set({ strict_experience })} aria-label="Only recommend jobs at my level" />
            <span>
              <span className="font-semibold">Only recommend jobs at my level</span>
              <span className="block text-[13px] text-muted-foreground">Leaves out jobs that state another level, more experience or another kind of employment. Jobs that do not say stay in.</span>
            </span>
          </label>
        </div>
      </Card>

      <Card>
        <CardHeader title="About you" />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Headline">
            {(field) => <Input {...field} value={draft.headline} maxLength={200} onChange={(event) => set({ headline: event.target.value })} />}
          </Field>
          <Field label="Phone" hint="Not used for matching.">
            {(field) => <Input {...field} type="tel" value={draft.phone} maxLength={40} onChange={(event) => set({ phone: event.target.value })} />}
          </Field>
          <Field label="Summary" className="sm:col-span-2">
            {(field) => <Textarea {...field} value={draft.summary} maxLength={5000} onChange={(event) => set({ summary: event.target.value })} />}
          </Field>
        </div>
      </Card>

      <Card>
        <CardHeader title="Skills" description="Known spellings are unified when you save, for example “golang” becomes “Go”." action={<ConfidenceBadge value={confidence.skills} />} />
        <Field label="Your skills">
          {(field) => <TagInput {...field} values={draft.skills} onChange={(skills) => set({ skills })} placeholder="Python" />}
        </Field>
      </Card>

      <ListCard
        title="Experience"
        badge={<ConfidenceBadge value={confidence.experience} />}
        addLabel="Add position"
        items={draft.experience}
        blank={{ kind: "professional" as ExperienceKind, title: "", company: "", period: "", description: "" }}
        onChange={(experience) => set({ experience })}
        describe={(item) => item.title || "position"}
      >
        {(item, update) => (
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Title">{(field) => <Input {...field} value={item.title} maxLength={200} onChange={(event) => update({ title: event.target.value })} />}</Field>
            <Field label="Company">{(field) => <Input {...field} value={item.company} maxLength={200} onChange={(event) => update({ company: event.target.value })} />}</Field>
            <Field label="Period">{(field) => <Input {...field} value={item.period} maxLength={60} placeholder="Jan 2023 - Present" onChange={(event) => update({ period: event.target.value })} />}</Field>
            <Field label="Kind" className="sm:col-span-1">
              {(field) => (
                <Select {...field} value={item.kind} onChange={(event) => update({ kind: event.target.value as ExperienceKind })}>
                  {Object.entries(KIND_LABELS).map(([kind, label]) => (
                    <option key={kind} value={kind}>
                      {label}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="What you did" className="sm:col-span-3">
              {(field) => <Textarea {...field} value={item.description} maxLength={5000} onChange={(event) => update({ description: event.target.value })} />}
            </Field>
          </div>
        )}
      </ListCard>

      <ListCard title="Projects" badge={<ConfidenceBadge value={confidence.projects} />} addLabel="Add project" items={draft.projects} blank={{ name: "", description: "" }} onChange={(projects) => set({ projects })} describe={(item) => item.name || "project"}>
        {(item, update) => (
          <div className="grid gap-4">
            <Field label="Name">{(field) => <Input {...field} value={item.name} maxLength={200} onChange={(event) => update({ name: event.target.value })} />}</Field>
            <Field label="Description">{(field) => <Textarea {...field} value={item.description} maxLength={5000} onChange={(event) => update({ description: event.target.value })} />}</Field>
          </div>
        )}
      </ListCard>

      <ListCard
        title="Education"
        badge={<ConfidenceBadge value={confidence.education} />}
        addLabel="Add education"
        items={draft.education}
        blank={{ degree: "", institution: "", level: "bachelor" as EducationLevel, year: "" }}
        onChange={(education) => set({ education })}
        describe={(item) => item.degree || item.institution || "education"}
      >
        {(item, update) => (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Degree">{(field) => <Input {...field} value={item.degree} maxLength={200} onChange={(event) => update({ degree: event.target.value })} />}</Field>
            <Field label="Institution">{(field) => <Input {...field} value={item.institution} maxLength={200} onChange={(event) => update({ institution: event.target.value })} />}</Field>
            <Field label="Level">
              {(field) => (
                <Select {...field} value={item.level} onChange={(event) => update({ level: event.target.value as EducationLevel })}>
                  {EDUCATION_LEVELS.map((level) => (
                    <option key={level} value={level}>
                      {EDUCATION_LABELS[level]}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="Years">{(field) => <Input {...field} value={item.year} maxLength={40} onChange={(event) => update({ year: event.target.value })} />}</Field>
          </div>
        )}
      </ListCard>

      <Card>
        <CardHeader title="Certifications" action={<ConfidenceBadge value={confidence.certifications} />} />
        <Field label="Your certifications">
          {(field) => <TagInput {...field} values={draft.certifications} onChange={(certifications) => set({ certifications })} placeholder="AWS Cloud Practitioner" />}
        </Field>
      </Card>

      {dirty && (
        <div className="sticky bottom-4 z-20 flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-navy px-5 py-3.5 text-white shadow-lift">
          <p className="text-sm font-semibold">You have unsaved changes.</p>
          <div className="flex gap-2">
            <Button variant="ghost" className="hover:bg-white/10" onClick={() => setDraft(saved)}>
              Discard
            </Button>
            <Button type="submit" loading={save.isPending}>
              Save profile
            </Button>
          </div>
        </div>
      )}
    </form>
  );
}

const KIND_LABELS: Record<ExperienceKind, string> = {
  professional: "Job",
  internship: "Internship",
  research: "Research",
  academic: "Academic project",
};

const CONFIDENCE = {
  high: { label: "Read reliably", tone: "success" },
  medium: { label: "Please check", tone: "warning" },
  low: { label: "Little found", tone: "danger" },
} as const;

/** How well a section of the resume was recognised. Gone once the profile is saved. */
function ConfidenceBadge({ value }: { value?: Confidence }) {
  return value ? <Badge tone={CONFIDENCE[value].tone}>{CONFIDENCE[value].label}</Badge> : null;
}

/** What the dated entries add up to, so that the number can be checked. */
function experienceHint({ experience_summary: found }: Profile): string {
  const parts = [
    found.internship_months > 0 && `${durationLabel(found.internship_months)} of internships`,
    found.research_months > 0 && `${durationLabel(found.research_months)} of research`,
  ].filter(Boolean);
  return `Jobs only. Your dated jobs add up to ${durationLabel(found.professional_months)}${parts.length ? `, plus ${parts.join(" and ")}` : ""}.`;
}

interface ListCardProps<T> {
  title: string;
  badge?: ReactNode;
  addLabel: string;
  items: T[];
  blank: T;
  onChange: (items: T[]) => void;
  describe: (item: T) => string;
  children: (item: T, update: (changes: Partial<T>) => void) => ReactNode;
}

function ListCard<T extends object>({ title, badge, addLabel, items, blank, onChange, describe, children }: ListCardProps<T>) {
  return (
    <Card>
      <CardHeader
        title={title}
        action={
          <div className="flex flex-wrap items-center gap-2">
            {badge}
            <Button variant="outline" size="sm" onClick={() => onChange([...items, { ...blank }])}>
              <Plus aria-hidden /> {addLabel}
            </Button>
          </div>
        }
      />
      {items.length === 0 && <p className="text-sm text-muted-foreground">Nothing added yet.</p>}
      <ul className="divide-y">
        {items.map((item, index) => (
          <li key={index} className="py-5 first:pt-0 last:pb-0">
            {children(item, (changes) => onChange(items.map((other, i) => (i === index ? { ...other, ...changes } : other))))}
            <Button variant="ghost" size="sm" className="mt-2 -ml-3 text-danger" aria-label={`Remove ${describe(item)}`} onClick={() => onChange(items.filter((_, i) => i !== index))}>
              <Trash2 aria-hidden /> Remove
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  );
}
