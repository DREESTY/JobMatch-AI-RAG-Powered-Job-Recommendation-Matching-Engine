"use client";

import { useEffect, useRef, useState } from "react";

import { EMPLOYMENT_LABELS, LEVEL_LABELS, SCOPE_LABELS } from "@/lib/format";
import { EMPLOYMENT_TYPES, EXPERIENCE_LEVELS, type JobFacets } from "@/lib/types";

import { Field, Input, Select } from "./ui/field";

/** Text field that reports its value once typing pauses. */
export function DebouncedInput({ value, onChange, delay = 350, ...props }: {
  value: string;
  onChange: (value: string) => void;
  delay?: number;
} & Omit<React.ComponentProps<"input">, "value" | "onChange">) {
  const [draft, setDraft] = useState(value);
  const [committed, setCommitted] = useState(value);
  if (value !== committed) {
    // The value was changed from outside, e.g. by "Clear filters".
    setCommitted(value);
    setDraft(value);
  }
  const report = useRef(onChange);
  useEffect(() => {
    report.current = onChange;
  });
  useEffect(() => {
    if (draft === value) return;
    const timer = setTimeout(() => report.current(draft), delay);
    return () => clearTimeout(timer);
  }, [draft, value, delay]);
  return <Input value={draft} onChange={(event) => setDraft(event.target.value)} {...props} />;
}

export const NO_FILTERS = {
  title: "",
  company: "",
  market: "india",
  city: "",
  state: "",
  location: "",
  category: "",
  experience_level: "",
  early_career: "",
  graduate_program: "",
  employment_type: "",
  remote_scope: "",
  country: "",
  source_type: "",
  source: "",
  posted_within_days: "",
  remote_only: "",
};
export type JobFilterValues = typeof NO_FILTERS;

/** Filters as the API expects them. "Anywhere" is the absence of a condition there. */
export function filterQuery(values: JobFilterValues) {
  const picked = Object.fromEntries(Object.keys(NO_FILTERS).map((key) => [key, values[key as keyof JobFilterValues]])) as JobFilterValues;
  return { ...picked, market: values.market === "anywhere" ? "" : values.market };
}

/** The same for a JSON body, which has typed values. */
export function filterBody(values: JobFilterValues) {
  const { experience_level, employment_type, remote_scope, posted_within_days, remote_only, early_career, graduate_program, ...text } = filterQuery(values);
  return {
    ...text,
    experience_level: experience_level || null,
    employment_type: employment_type || null,
    remote_scope: remote_scope || null,
    posted_within_days: Number(posted_within_days) || null,
    remote_only: remote_only === "true",
    early_career: early_career === "true",
    graduate_program: graduate_program === "true",
  };
}

const MARKETS = [
  ["india", "India and remote for India"],
  ["in_india", "Workplace in India"],
  ["remote_india", "Remote, open to India"],
  ["anywhere", "Anywhere"],
];
const PERIODS = [
  ["1", "Last 24 hours"],
  ["3", "Last 3 days"],
  ["7", "Last 7 days"],
  ["30", "Last 30 days"],
];
const SOURCE_TYPES = [
  ["direct", "Employers directly"],
  ["aggregator", "Job boards"],
];
const CHECKBOXES = [
  ["early_career", "Early career"],
  ["graduate_program", "Graduate programmes"],
  ["remote_only", "Remote only"],
] as const;

const asOptions = (names: string[] = []) => names.map((name) => [name, name]);

interface Props {
  values: JobFilterValues;
  facets?: JobFacets;
  onChange: (changes: Partial<JobFilterValues>) => void;
}

export function JobFilterFields({ values, facets, onChange }: Props) {
  const choice = (key: keyof JobFilterValues, label: string, any: string | null, options: string[][]) => (
    <Field label={label}>
      {(field) => (
        <Select {...field} value={values[key]} onChange={(event) => onChange({ [key]: event.target.value })}>
          {any && <option value="">{any}</option>}
          {options.map(([value, text]) => (
            <option key={value} value={value}>
              {text}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
  const text = (key: "title" | "company" | "location", label: string, placeholder: string) => (
    <Field label={label}>{(field) => <DebouncedInput {...field} placeholder={placeholder} value={values[key]} onChange={(value) => onChange({ [key]: value })} />}</Field>
  );
  return (
    <>
      {choice("market", "Where you can work", null, MARKETS)}
      {choice("city", "City in India", "All cities", asOptions(facets?.cities))}
      {choice("state", "State", "All states", asOptions(facets?.states))}
      {choice("experience_level", "Experience level", "Any level", EXPERIENCE_LEVELS.map((level) => [level, LEVEL_LABELS[level]]))}
      {choice("employment_type", "Employment type", "Any type", EMPLOYMENT_TYPES.map((type) => [type, EMPLOYMENT_LABELS[type]]))}
      {choice("source_type", "Published by", "Employers and job boards", SOURCE_TYPES)}
      {choice("source", "Source", "All sources", asOptions(facets?.sources))}
      {choice("posted_within_days", "Date posted", "Any time", PERIODS)}
      {text("title", "Job title", "Any title")}
      {text("company", "Company", "Any company")}
      {text("location", "Location", "City, region or country")}
      {choice("category", "Category", "All categories", asOptions(facets?.categories))}
      {choice("remote_scope", "Remote eligibility", "Any", Object.entries(SCOPE_LABELS))}
      {values.market === "anywhere" && choice("country", "Country", "All countries", asOptions(facets?.countries))}
      <fieldset className="flex flex-wrap items-center gap-x-6 gap-y-2 sm:col-span-2 lg:col-span-4">
        <legend className="sr-only">More conditions</legend>
        {CHECKBOXES.map(([key, label]) => (
          <label key={key} className="flex items-center gap-2.5 text-sm font-semibold">
            <input type="checkbox" className="size-4 accent-primary" checked={values[key] === "true"} onChange={(event) => onChange({ [key]: event.target.checked ? "true" : "" })} />
            {label}
          </label>
        ))}
      </fieldset>
    </>
  );
}
