"use client";

import { LoaderCircle, Upload } from "lucide-react";
import { type DragEvent, useRef, useState } from "react";

import { cn } from "@/lib/utils";

interface Props {
  label: string;
  hint: string;
  accept: string;
  busy: boolean;
  busyLabel: string;
  onFile: (file: File) => void;
}

export function FileDrop({ label, hint, accept, busy, busyLabel, onFile }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files[0];
    if (file && !busy) onFile(file);
  };

  return (
    <label
      onDragOver={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
      className={cn(
        "flex cursor-pointer flex-col items-center rounded-2xl border-2 border-dashed px-6 py-9 text-center transition-colors focus-within:border-primary hover:border-primary/50 hover:bg-primary-soft/40",
        dragging && "border-primary bg-primary-soft",
        busy && "pointer-events-none",
      )}
    >
      <span className="grid size-12 place-items-center rounded-2xl bg-primary-soft text-primary">
        {busy ? <LoaderCircle className="size-5 animate-spin" aria-hidden /> : <Upload className="size-5" aria-hidden />}
      </span>
      <span className="mt-4 font-bold" aria-live="polite">
        {busy ? busyLabel : label}
      </span>
      <span className="mt-1 text-sm text-muted-foreground">{hint}</span>
      <input
        ref={input}
        type="file"
        accept={accept}
        disabled={busy}
        aria-label={label}
        className="sr-only"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) onFile(file);
          event.target.value = ""; // so that the same file can be chosen again
        }}
      />
    </label>
  );
}
