"use client";

import { FlaskConical, Globe } from "lucide-react";
import Link from "next/link";

import { timeAgo } from "@/lib/format";
import { useMe, useStatistics, useSyncStatus } from "@/lib/queries";
import { cn } from "@/lib/utils";

import { EmptyState } from "./states";
import { Button } from "./ui/button";

interface SwitchProps {
  demo: boolean;
  onChange: (demo: boolean) => void;
}

/** Chooses between real and demo jobs. The two are never shown together. */
export function CatalogueSwitch({ demo, onChange }: SwitchProps) {
  const statistics = useStatistics();
  if (!statistics.data?.demo_jobs && !demo) return null;
  return (
    <div role="group" aria-label="Kind of jobs" className="inline-flex rounded-xl border bg-card p-1">
      {[
        { value: false, label: "Real jobs" },
        { value: true, label: "Demo data" },
      ].map((option) => (
        <button
          key={option.label}
          type="button"
          aria-pressed={demo === option.value}
          onClick={() => onChange(option.value)}
          className={cn("rounded-lg px-3 py-1.5 text-[13px] font-semibold", demo === option.value ? "bg-primary text-white" : "text-muted-foreground hover:bg-muted")}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

export function DemoNotice() {
  return (
    <p role="note" className="mb-5 flex items-center gap-3 rounded-2xl border border-warning/30 bg-warning-soft px-5 py-3.5 text-sm font-medium">
      <FlaskConical className="size-4 shrink-0 text-warning" aria-hidden />
      <span>
        <strong>Demo data.</strong> These jobs are made up to try out the application. They are not vacancies.
      </span>
    </p>
  );
}

/** Shown instead of silently falling back to demo jobs. */
export function NoRealJobs({ onShowDemo }: { onShowDemo: () => void }) {
  const me = useMe();
  const statistics = useStatistics();
  return (
    <EmptyState
      icon={Globe}
      title="No real jobs yet"
      action={
        <>
          {me.data?.is_admin && (
            <Button asChild>
              <Link href="/sources">Manage job sources</Link>
            </Button>
          )}
          {Boolean(statistics.data?.demo_jobs) && (
            <Button variant="outline" onClick={onShowDemo}>
              View demo data
            </Button>
          )}
        </>
      }
    >
      No real jobs have been synchronized yet. Connect a job provider or run a synchronization to discover current opportunities.
    </EmptyState>
  );
}

/** Where the jobs come from and how current they are. */
export function SourcesLine() {
  const status = useSyncStatus();
  const sources = status.data?.sources.filter((source) => source.active_jobs > 0) ?? [];
  if (!status.data || !sources.length) return null;
  return (
    <p className="mt-4 text-[13px] text-muted-foreground">
      <span className="font-semibold text-foreground">{status.data.active_jobs.toLocaleString("en")} open jobs</span> from{" "}
      {sources.map((source, index) => (
        <span key={source.key}>
          {index > 0 && ", "}
          <a href={source.homepage} target="_blank" rel="noopener" className="font-semibold hover:text-primary hover:underline">
            {source.name}
          </a>
        </span>
      ))}
      {status.data.last_success_at && `. Last synchronised ${timeAgo(status.data.last_success_at)}.`}
    </p>
  );
}
