"use client";

import { X } from "lucide-react";
import { type KeyboardEvent, useState } from "react";

interface Props {
  id?: string;
  values: string[];
  onChange: (values: string[]) => void;
  placeholder?: string;
  "aria-describedby"?: string;
}

/** Free-form list. Enter or a comma adds an entry; Backspace in an empty field removes one. */
export function TagInput({ id, values, onChange, placeholder, ...aria }: Props) {
  const [draft, setDraft] = useState("");

  const add = (text: string) => {
    const known = new Set(values.map((value) => value.toLowerCase()));
    const added = text
      .split(",")
      .map((part) => part.trim())
      .filter((part) => part && !known.has(part.toLowerCase()) && known.add(part.toLowerCase()));
    if (added.length) onChange([...values, ...added]);
    setDraft("");
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter" || event.key === ",") {
      event.preventDefault();
      add(draft);
    } else if (event.key === "Backspace" && !draft && values.length) {
      onChange(values.slice(0, -1));
    }
  };

  return (
    <div className="flex min-h-10 flex-wrap items-center gap-1.5 rounded-xl border bg-card p-1.5 shadow-xs focus-within:border-primary focus-within:outline-2 focus-within:outline-primary/40">
      {values.map((value) => (
        <span key={value} className="inline-flex max-w-full items-center gap-1 rounded-lg bg-primary-soft py-1 pr-1 pl-2.5 text-[13px] font-semibold text-primary-hover">
          <span className="truncate">{value}</span>
          <button type="button" aria-label={`Remove ${value}`} className="rounded p-0.5 hover:bg-primary/15" onClick={() => onChange(values.filter((other) => other !== value))}>
            <X className="size-3.5" aria-hidden />
          </button>
        </span>
      ))}
      <input
        id={id}
        value={draft}
        placeholder={values.length ? "Add…" : placeholder}
        className="h-7 min-w-28 flex-1 bg-transparent px-1.5 text-sm outline-none placeholder:text-muted-foreground/70"
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={onKeyDown}
        onBlur={() => add(draft)}
        {...aria}
      />
    </div>
  );
}
