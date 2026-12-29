"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Lock, Plus, RefreshCw } from "lucide-react";
import { type ReactNode, useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { Pagination } from "@/components/pagination";
import { EmptyState, ErrorState, Skeleton } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field, Input, Select } from "@/components/ui/field";
import { Switch } from "@/components/ui/switch";
import { api, ApiError, errorMessage } from "@/lib/api";
import { externalUrl, plural, timeAgo } from "@/lib/format";
import { useInvalidateMatches } from "@/lib/queries";
import type { CompanyBoard, Page, ProviderAdmin, ProviderStatus, SyncRun } from "@/lib/types";

const STATUS: Record<ProviderStatus, { label: string; tone: "success" | "warning" | "danger" | "neutral" }> = {
  operational: { label: "Operational", tone: "success" },
  awaiting_configuration: { label: "Awaiting configuration", tone: "warning" },
  not_synchronised: { label: "Not synchronised yet", tone: "neutral" },
  failing: { label: "Failing", tone: "danger" },
  disabled: { label: "Disabled", tone: "neutral" },
};

const RUN_TONES = { running: "neutral", success: "success", partial: "warning", failed: "danger" } as const;

export default function SourcesPage() {
  const queryClient = useQueryClient();
  const invalidate = useInvalidateMatches();
  const providers = useQuery({
    queryKey: ["admin", "providers"],
    queryFn: () => api<ProviderAdmin[]>("/admin/jobs/providers"),
    refetchInterval: (query) => (query.state.data?.some((provider) => provider.running) ? 3000 : 30_000),
  });
  const refresh = () => Promise.all([queryClient.invalidateQueries({ queryKey: ["admin"] }), invalidate()]);

  const sync = useMutation({
    mutationFn: (provider: string | null) => api<{ started: string[] }>("/admin/jobs/sync", { method: "POST", json: { provider } }),
    onSuccess: ({ started }) => {
      if (started.length) toast.success(`Synchronisation started for ${plural(started.length, "source")}`);
      else toast.info("Nothing can be synchronised right now");
      // The runs begin after the response, so the first look is a moment later.
      setTimeout(refresh, 1500);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  const toggle = useMutation({
    mutationFn: ({ key, enabled }: { key: string; enabled: boolean }) => api<ProviderAdmin[]>(`/admin/jobs/providers/${key}`, { method: "PUT", json: { enabled } }),
    onSuccess: (data) => queryClient.setQueryData(["admin", "providers"], data),
    onError: (error) => toast.error(errorMessage(error)),
  });

  const forbidden = providers.error instanceof ApiError && providers.error.status === 403;
  return (
    <>
      <title>Job sources · JobMatch AI</title>
      <PageHeader
        title="Job sources"
        description="Where vacancies come from, and how their synchronisation is going."
        action={
          providers.data && (
            <Button loading={sync.isPending} onClick={() => sync.mutate(null)}>
              {!sync.isPending && <RefreshCw aria-hidden />} Synchronise all
            </Button>
          )
        }
      />
      {providers.isPending ? (
        <div role="status" aria-label="Loading" className="space-y-4">
          <Skeleton className="h-48" />
          <Skeleton className="h-48" />
        </div>
      ) : forbidden ? (
        <EmptyState icon={Lock} title="For administrators only">
          Your account may not manage job sources.
        </EmptyState>
      ) : providers.isError ? (
        <ErrorState error={providers.error} onRetry={() => providers.refetch()} />
      ) : (
        <>
          <ul className="grid gap-5 lg:grid-cols-2">
            {providers.data.map((provider) => (
              <li key={provider.key}>
                <ProviderCard
                  provider={provider}
                  busy={sync.isPending}
                  onSync={() => sync.mutate(provider.key)}
                  onToggle={(enabled) => toggle.mutate({ key: provider.key, enabled })}
                />
              </li>
            ))}
          </ul>
          <CompanyBoards providers={providers.data} />
          <SyncLog providers={providers.data} />
        </>
      )}
    </>
  );
}

interface CardProps {
  provider: ProviderAdmin;
  busy: boolean;
  onSync: () => void;
  onToggle: (enabled: boolean) => void;
}

function ProviderCard({ provider, busy, onSync, onToggle }: CardProps) {
  const status = STATUS[provider.status];
  const run = provider.last_run;
  const counts: [string, ReactNode][] = [
    ["Active jobs", provider.active_jobs],
    ["Inactive jobs", provider.inactive_jobs],
    ["Imported", run?.created ?? "–"],
    ["Updated", run?.updated ?? "–"],
    ["Duplicates", run?.duplicates ?? "–"],
    ["Closed", run?.deactivated ?? "–"],
  ];
  return (
    <Card className="flex h-full flex-col">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <h2 className="flex flex-wrap items-center gap-2 text-lg font-bold">
            {provider.name}
            <Badge tone={status.tone}>{status.label}</Badge>
            <Badge tone="outline">{provider.source_type === "JOB_AGGREGATOR" ? "Job board" : "Direct employers"}</Badge>
            {provider.running && <Badge tone="primary">Running</Badge>}
            {provider.overdue && !provider.running && <Badge tone="warning">Overdue</Badge>}
          </h2>
          <p className="mt-1.5 text-sm text-muted-foreground">{provider.coverage}</p>
        </div>
        <Switch aria-label={`Use ${provider.name}`} checked={provider.enabled} onCheckedChange={onToggle} />
      </div>
      {provider.missing_settings.length > 0 && (
        <p className="mt-4 rounded-xl bg-warning-soft px-4 py-3 text-sm">
          Set{" "}
          {provider.missing_settings.map((name, index) => (
            <span key={name}>
              {index > 0 && " and "}
              <code className="font-semibold break-all">{name}</code>
            </span>
          ))}{" "}
          on the server to use this source.
        </p>
      )}
      <dl className="mt-5 grid grid-cols-3 gap-4">
        {counts.map(([label, value]) => (
          <div key={label}>
            <dt className="text-[13px] text-muted-foreground">{label}</dt>
            <dd className="font-bold tabular-nums">{typeof value === "number" ? value.toLocaleString("en") : value}</dd>
          </div>
        ))}
      </dl>
      {run?.error && provider.consecutive_failures > 0 && (
        <p className="mt-4 rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger">
          {run.error}
          {provider.consecutive_failures > 1 && ` ${provider.consecutive_failures} failures in a row.`}
        </p>
      )}
      <p className="mt-4 flex-1 text-[13px] text-muted-foreground">
        {provider.last_success_at ? `Last synchronised ${timeAgo(provider.last_success_at)}.` : "Never synchronised."} Every {provider.sync_interval_hours} hours.
      </p>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button variant="outline" size="sm" disabled={busy || provider.running || !provider.enabled || !provider.configured} onClick={onSync} aria-label={`Synchronise ${provider.name}`}>
          <RefreshCw aria-hidden /> Synchronise
        </Button>
        <Button asChild variant="ghost" size="sm">
          <a href={provider.documentation} target="_blank" rel="noopener">
            API documentation <ExternalLink aria-hidden />
          </a>
        </Button>
      </div>
    </Card>
  );
}

const BOARD_STATUS: Record<CompanyBoard["status"], { label: string; tone: "success" | "warning" | "danger" | "neutral" }> = {
  active: { label: "Active", tone: "success" },
  unverified: { label: "Not checked yet", tone: "neutral" },
  failing: { label: "Failing", tone: "warning" },
  not_found: { label: "Board not found", tone: "danger" },
  watchlist: { label: "Careers page only", tone: "neutral" },
};

/** The employers whose own job boards are read. */
function CompanyBoards({ providers }: { providers: ProviderAdmin[] }) {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [adding, setAdding] = useState(false);
  const boards = useQuery({ queryKey: ["admin", "companies"], queryFn: () => api<CompanyBoard[]>("/admin/jobs/companies") });
  const names = Object.fromEntries(providers.map((provider) => [provider.key, provider.name]));
  const done = () => queryClient.invalidateQueries({ queryKey: ["admin", "companies"] });
  const onError = (error: unknown) => toast.error(errorMessage(error));
  const change = useMutation({
    mutationFn: ({ id, enabled }: { id: number; enabled?: boolean }) =>
      enabled === undefined ? api<CompanyBoard>(`/admin/jobs/companies/${id}/verify`, { method: "POST" }) : api<CompanyBoard>(`/admin/jobs/companies/${id}`, { method: "PUT", json: { enabled } }),
    onSuccess: done,
    onError,
  });
  const add = useMutation({
    mutationFn: (json: object) => api<CompanyBoard>("/admin/jobs/companies", { method: "POST", json }),
    onSuccess: async (board) => {
      toast.success(`${board.company} added with ${plural(board.published_jobs, "published job")}`);
      setAdding(false);
      await done();
    },
    onError,
  });
  const shown = boards.data?.filter((board) => board.company.toLowerCase().includes(search.trim().toLowerCase())) ?? [];
  return (
    <Card className="mt-5">
      <CardHeader
        title="Employers"
        description="Job boards that employers publish themselves. A board is checked before it is added."
        action={
          <div className="flex flex-wrap gap-2">
            <Input aria-label="Find an employer" placeholder="Find an employer" className="w-44" value={search} onChange={(event) => setSearch(event.target.value)} />
            <Button variant="outline" aria-expanded={adding} onClick={() => setAdding(!adding)}>
              <Plus aria-hidden /> Add employer
            </Button>
          </div>
        }
      />
      {adding && (
        <form
          className="mb-6 grid items-end gap-4 rounded-xl bg-background p-4 sm:grid-cols-2 lg:grid-cols-5"
          onSubmit={(event) => {
            event.preventDefault();
            add.mutate(Object.fromEntries(new FormData(event.currentTarget)));
          }}
        >
          <Field label="Employer">{(field) => <Input {...field} name="company" required maxLength={200} />}</Field>
          <Field label="System">
            {(field) => (
              <Select {...field} name="ats">
                {providers
                  .filter((provider) => provider.source_type !== "JOB_AGGREGATOR")
                  .map((provider) => (
                    <option key={provider.key} value={provider.key}>
                      {provider.name}
                    </option>
                  ))}
              </Select>
            )}
          </Field>
          <Field label="Board identifier">{(field) => <Input {...field} name="identifier" required maxLength={100} placeholder="from the board's address" />}</Field>
          <Field label="Careers page (optional)">{(field) => <Input {...field} name="careers_url" type="url" maxLength={2000} />}</Field>
          <Button type="submit" loading={add.isPending}>
            Check and add
          </Button>
        </form>
      )}
      {boards.isPending ? (
        <Skeleton className="h-40" />
      ) : boards.isError ? (
        <p role="alert" className="text-sm text-danger">
          {errorMessage(boards.error)}
        </p>
      ) : (
        <div className="relative max-h-[460px] overflow-auto" tabIndex={0} role="region" aria-label="Employers">
          <table className="w-full min-w-[680px] text-left text-sm">
            <thead className="sticky top-0 bg-card text-[13px] text-muted-foreground">
              <tr className="border-b">
                {["Employer", "System", "Status", "Published", "Imported", "Checked", ""].map((title) => (
                  <th key={title} scope="col" className="py-2 pr-4 font-semibold">
                    {title || <span className="sr-only">Actions</span>}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y">
              {shown.map((board) => (
                <tr key={board.id}>
                  <td className="py-2.5 pr-4">
                    <a href={externalUrl(board.careers_url)} target="_blank" rel="noopener" className="font-semibold hover:text-primary hover:underline">
                      {board.company}
                    </a>
                    {(board.error || board.note) && <span className="block max-w-80 text-[13px] text-muted-foreground">{board.error || board.note}</span>}
                  </td>
                  <td className="py-2.5 pr-4">{board.ats ? (names[board.ats] ?? board.ats) : "–"}</td>
                  <td className="py-2.5 pr-4">
                    <Badge tone={BOARD_STATUS[board.status].tone}>{BOARD_STATUS[board.status].label}</Badge>
                  </td>
                  <td className="py-2.5 pr-4 tabular-nums">{board.ats ? board.published_jobs : "–"}</td>
                  <td className="py-2.5 pr-4 tabular-nums">{board.ats ? board.relevant_jobs : "–"}</td>
                  <td className="py-2.5 pr-4 whitespace-nowrap">{board.last_checked_at ? timeAgo(board.last_checked_at) : "–"}</td>
                  <td className="py-2.5">
                    {board.ats && (
                      <span className="flex items-center justify-end gap-2">
                        <Button variant="ghost" size="sm" disabled={change.isPending} onClick={() => change.mutate({ id: board.id })} aria-label={`Check ${board.company}`}>
                          Check
                        </Button>
                        <Switch aria-label={`Read ${board.company}`} checked={board.enabled} disabled={change.isPending} onCheckedChange={(enabled) => change.mutate({ id: board.id, enabled })} />
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function SyncLog({ providers }: { providers: ProviderAdmin[] }) {
  const [filter, setFilter] = useState({ provider: "", status: "", page: 1 });
  const log = useQuery({
    queryKey: ["admin", "logs", filter],
    queryFn: () => api<Page<SyncRun>>("/admin/jobs/sync/logs", { query: { ...filter, page_size: 15 } }),
    placeholderData: keepPreviousData,
  });
  const names = Object.fromEntries(providers.map((provider) => [provider.key, provider.name]));
  return (
    <Card className="mt-5">
      <CardHeader
        title="Synchronisation log"
        action={
          <div className="flex flex-wrap gap-2">
            <Select aria-label="Source" className="w-auto" value={filter.provider} onChange={(event) => setFilter({ ...filter, provider: event.target.value, page: 1 })}>
              <option value="">All sources</option>
              {providers.map((provider) => (
                <option key={provider.key} value={provider.key}>
                  {provider.name}
                </option>
              ))}
            </Select>
            <Select aria-label="Result" className="w-auto" value={filter.status} onChange={(event) => setFilter({ ...filter, status: event.target.value, page: 1 })}>
              <option value="">All results</option>
              <option value="success">Success</option>
              <option value="partial">Partial</option>
              <option value="failed">Failed</option>
            </Select>
          </div>
        }
      />
      {log.isPending ? (
        <Skeleton className="h-40" />
      ) : log.isError ? (
        <p role="alert" className="text-sm text-danger">
          {errorMessage(log.error)}
        </p>
      ) : !log.data.items.length ? (
        <p className="text-sm text-muted-foreground">No entries.</p>
      ) : (
        <>
          <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label="Synchronisation runs">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="text-[13px] text-muted-foreground">
                <tr className="border-b">
                  {["Source", "Started", "Result", "Read", "New", "Updated", "Duplicates", "Closed", "Invalid"].map((title, index) => (
                    <th key={title} scope="col" className={`py-2 pr-4 font-semibold ${index > 2 ? "text-right" : ""}`}>
                      {title}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y">
                {log.data.items.map((run) => (
                  <tr key={run.id} className="align-top">
                    <td className="py-2.5 pr-4">
                      <span className="font-semibold">{names[run.provider] ?? run.provider}</span>
                      <span className="block text-[13px] text-muted-foreground">{run.query ?? run.trigger}</span>
                    </td>
                    <td className="py-2.5 pr-4 whitespace-nowrap">{timeAgo(run.started_at)}</td>
                    <td className="max-w-64 py-2.5 pr-4">
                      <Badge tone={RUN_TONES[run.status]}>{run.status}</Badge>
                      {run.error && <span className="mt-1 block text-[13px] text-muted-foreground">{run.error}</span>}
                    </td>
                    {[run.fetched, run.created, run.updated, run.duplicates, run.deactivated, run.invalid].map((value, index) => (
                      <td key={index} className="py-2.5 pr-4 text-right tabular-nums">
                        {value}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={log.data.page} pageSize={log.data.page_size} total={log.data.total} onChange={(page) => setFilter({ ...filter, page })} />
        </>
      )}
    </Card>
  );
}
