"use client";

import { useQuery } from "@tanstack/react-query";
import { Globe } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { api, errorMessage } from "@/lib/api";
import { externalUrl, timeAgo } from "@/lib/format";
import { useMe, useSyncStatus } from "@/lib/queries";
import type { Company } from "@/lib/types";

import { EmptyState } from "./states";
import { Button } from "./ui/button";

/** Shown while the catalogue is empty. Nothing is ever put in place of missing vacancies. */
export function NoJobsYet() {
  const me = useMe();
  return (
    <EmptyState
      icon={Globe}
      title="No jobs yet"
      action={
        me.data?.is_admin && (
          <Button asChild>
            <Link href="/sources">Manage job sources</Link>
          </Button>
        )
      }
    >
      The job catalogue is still empty. Jobs appear here after the next synchronisation with the job boards, which runs in the background.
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

/** Employers that are read directly, and others whose careers page has to be opened by hand. */
export function CompanyDirectory() {
  const [open, setOpen] = useState(false);
  const companies = useQuery({ queryKey: ["companies"], queryFn: () => api<Company[]>("/jobs/companies"), enabled: open });
  const groups = [
    { title: "Read directly from the employer", items: companies.data?.filter((item) => item.status === "active" && item.relevant_jobs > 0) ?? [] },
    { title: "Not connected. Check these careers pages yourself", items: companies.data?.filter((item) => item.status === "watchlist") ?? [] },
  ];
  return (
    <details className="mt-10 rounded-2xl border bg-card px-5 py-4" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="text-sm font-bold">Employers in the directory</summary>
      {companies.isPending && open && <p className="mt-4 text-sm text-muted-foreground">Loading…</p>}
      {companies.isError && <p className="mt-4 text-sm text-danger">{errorMessage(companies.error)}</p>}
      {groups.map(
        ({ title, items }) =>
          items.length > 0 && (
            <section key={title} className="mt-5">
              <h2 className="text-[13px] font-semibold text-muted-foreground">{title}</h2>
              <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1.5 text-sm">
                {items.map((item) => (
                  <li key={item.company}>
                    <a href={externalUrl(item.careers_url)} target="_blank" rel="noopener" className="font-semibold hover:text-primary hover:underline">
                      {item.company}
                    </a>
                    {item.relevant_jobs > 0 && <span className="text-muted-foreground tabular-nums"> {item.relevant_jobs}</span>}
                  </li>
                ))}
              </ul>
            </section>
          ),
      )}
    </details>
  );
}
