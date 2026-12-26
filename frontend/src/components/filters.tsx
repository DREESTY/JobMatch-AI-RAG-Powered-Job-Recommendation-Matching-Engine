"use client";

import { useEffect, useRef, useState } from "react";

import { EMPLOYMENT_LABELS, LEVEL_LABELS } from "@/lib/format";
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

export interface JobFilterValues {
  title: string;
  company: string;
  location: string;
  category: string;
  experience_level: string;
  employment_type: string;
  country: string;
  source: string;
  posted_within_days: string;
  remote_only: string;
}

export const NO_FILTERS: JobFilterValues = {
  title: "",
  company: "",
  location: "",
  category: "",
  experience_level: "",
  employment_type: "",
  country: "",
  source: "",
  posted_within_days: "",
  remote_only: "",
};

const PERIODS = [
  ["1", "Last 24 hours"],
  ["3", "Last 3 days"],
  ["7", "Last 7 days"],
  ["30", "Last 30 days"],
];

interface Props {
  values: JobFilterValues;
  facets?: JobFacets;
  /** Demo jobs have neither a source nor a publication date. */
  demo?: boolean;
  onChange: (changes: Partial<JobFilterValues>) => void;
}

export function JobFilterFields({ values, facets, demo, onChange }: Props) {
  return (
    <>
      <Field label="Job title">
        {(field) => <DebouncedInput {...field} placeholder="Any title" value={values.title} onChange={(title) => onChange({ title })} />}
      </Field>
      <Field label="Company">
        {(field) => <DebouncedInput {...field} placeholder="Any company" value={values.company} onChange={(company) => onChange({ company })} />}
      </Field>
      <Field label="Location">
        {(field) => <DebouncedInput {...field} placeholder="City or country" value={values.location} onChange={(location) => onChange({ location })} />}
      </Field>
      <Field label="Category">
        {(field) => (
          <Select {...field} value={values.category} onChange={(event) => onChange({ category: event.target.value })}>
            <option value="">All categories</option>
            {facets?.categories.map((category) => (
              <option key={category}>{category}</option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Experience level">
        {(field) => (
          <Select {...field} value={values.experience_level} onChange={(event) => onChange({ experience_level: event.target.value })}>
            <option value="">Any level</option>
            {EXPERIENCE_LEVELS.map((level) => (
              <option key={level} value={level}>
                {LEVEL_LABELS[level]}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Employment type">
        {(field) => (
          <Select {...field} value={values.employment_type} onChange={(event) => onChange({ employment_type: event.target.value })}>
            <option value="">Any type</option>
            {EMPLOYMENT_TYPES.map((type) => (
              <option key={type} value={type}>
                {EMPLOYMENT_LABELS[type]}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Country">
        {(field) => (
          <Select {...field} value={values.country} onChange={(event) => onChange({ country: event.target.value })}>
            <option value="">All countries</option>
            {facets?.countries.map((country) => (
              <option key={country}>{country}</option>
            ))}
          </Select>
        )}
      </Field>
      {!demo && (
        <>
          <Field label="Source">
            {(field) => (
              <Select {...field} value={values.source} onChange={(event) => onChange({ source: event.target.value })}>
                <option value="">All sources</option>
                {facets?.sources.map((source) => (
                  <option key={source}>{source}</option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Date posted">
            {(field) => (
              <Select {...field} value={values.posted_within_days} onChange={(event) => onChange({ posted_within_days: event.target.value })}>
                <option value="">Any time</option>
                {PERIODS.map(([days, label]) => (
                  <option key={days} value={days}>
                    {label}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </>
      )}
      <label className="flex h-10 items-center gap-2.5 self-end text-sm font-semibold">
        <input type="checkbox" className="size-4 accent-primary" checked={values.remote_only === "true"} onChange={(event) => onChange({ remote_only: event.target.checked ? "true" : "" })} />
        Remote only
      </label>
    </>
  );
}
