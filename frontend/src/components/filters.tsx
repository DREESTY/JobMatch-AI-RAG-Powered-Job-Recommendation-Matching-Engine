"use client";

import { useEffect, useRef, useState } from "react";

import { EMPLOYMENT_LABELS, LEVEL_LABELS } from "@/lib/format";
import { EMPLOYMENT_TYPES, EXPERIENCE_LEVELS } from "@/lib/types";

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
}

interface Props {
  values: JobFilterValues;
  categories: string[];
  onChange: (changes: Partial<JobFilterValues>) => void;
}

export function JobFilterFields({ values, categories, onChange }: Props) {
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
            {categories.map((category) => (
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
    </>
  );
}
