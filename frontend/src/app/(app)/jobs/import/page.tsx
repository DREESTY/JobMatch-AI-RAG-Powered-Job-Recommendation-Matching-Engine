"use client";

import { useMutation } from "@tanstack/react-query";
import { ArrowLeft, Download } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { toast } from "sonner";

import { FileDrop } from "@/components/file-drop";
import { PageHeader } from "@/components/page-header";
import { TagInput } from "@/components/tag-input";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, ApiError, errorMessage } from "@/lib/api";
import { EMPLOYMENT_LABELS, LEVEL_LABELS, plural } from "@/lib/format";
import { useInvalidateMatches } from "@/lib/queries";
import { EMPLOYMENT_TYPES, EXPERIENCE_LEVELS, type IngestResult, type JobDetail } from "@/lib/types";

const TEMPLATE =
  "title,company,location,description,required_skills,preferred_skills,min_years,max_years,experience_level,education_requirement,employment_type,source_url\n" +
  'Data Analyst,Example Ltd,"Pune, India","Build dashboards and write SQL queries for the reporting team.",SQL; Excel,Tableau,1,3,mid,Bachelor\'s degree,full_time,https://example.com/jobs/1\n';

export default function ImportPage() {
  const [result, setResult] = useState<IngestResult | null>(null);
  return (
    <>
      <title>Add jobs · JobMatch AI</title>
      <Button asChild variant="ghost" size="sm" className="mb-4 -ml-3 text-muted-foreground">
        <Link href="/jobs">
          <ArrowLeft aria-hidden /> Find jobs
        </Link>
      </Button>
      <PageHeader title="Add jobs" description="Jobs you add are visible to you only and take part in search and matching right away." />
      <Tabs defaultValue="csv" onValueChange={() => setResult(null)} className="max-w-3xl">
        <TabsList aria-label="Ways to add jobs">
          <TabsTrigger value="csv">CSV file</TabsTrigger>
          <TabsTrigger value="board">Public job board</TabsTrigger>
          <TabsTrigger value="manual">Single job</TabsTrigger>
        </TabsList>
        <TabsContent value="csv" className="mt-4">
          <CsvImport onResult={setResult} />
        </TabsContent>
        <TabsContent value="board" className="mt-4">
          <BoardImport onResult={setResult} />
        </TabsContent>
        <TabsContent value="manual" className="mt-4">
          <ManualJob />
        </TabsContent>
      </Tabs>
      {result && <ImportResult result={result} />}
    </>
  );
}

function useImport(request: (input: never) => Promise<IngestResult>, onResult: (result: IngestResult | null) => void) {
  const invalidate = useInvalidateMatches();
  return useMutation({
    mutationFn: request,
    onMutate: () => onResult(null),
    onSuccess: async (result) => {
      onResult(result);
      await invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
}

function CsvImport({ onResult }: { onResult: (result: IngestResult | null) => void }) {
  const upload = useImport((file: File) => {
    const form = new FormData();
    form.set("file", file);
    return api<IngestResult>("/jobs/ingest", { method: "POST", form });
  }, onResult);
  return (
    <Card>
      <CardHeader
        title="Import a CSV file"
        description="Required columns: title, company, location, description. Missing skills, level and years are read from the description."
        action={
          <Button asChild variant="outline" size="sm">
            <a href={`data:text/csv;charset=utf-8,${encodeURIComponent(TEMPLATE)}`} download="jobs-template.csv">
              <Download aria-hidden /> Template
            </a>
          </Button>
        }
      />
      <FileDrop label="Choose a CSV file or drop it here" hint="Up to 2,000 jobs" accept=".csv,text/csv" busy={upload.isPending} busyLabel="Importing and indexing…" onFile={(file) => upload.mutate(file as never)} />
    </Card>
  );
}

function BoardImport({ onResult }: { onResult: (result: IngestResult | null) => void }) {
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState("20");
  const load = useImport(() => api<IngestResult>("/jobs/ingest/external", { method: "POST", json: { query, limit: Number(limit) } }), onResult);
  return (
    <Card>
      <CardHeader
        title="Import from Arbeitnow"
        description={
          <>
            Real, current openings from the free{" "}
            <a className="font-semibold text-primary hover:underline" href="https://www.arbeitnow.com" target="_blank" rel="noopener noreferrer">
              Arbeitnow
            </a>{" "}
            job board, mostly in Germany and remote. Each job links to its original posting.
          </>
        }
      />
      <form
        className="grid gap-4 sm:grid-cols-[1fr_8rem_auto]"
        onSubmit={(event) => {
          event.preventDefault();
          load.mutate(undefined as never);
        }}
      >
        <Field label="Keywords" hint="All words must appear. Leave empty for any technical job.">
          {(field) => <Input {...field} value={query} maxLength={100} placeholder="python" onChange={(event) => setQuery(event.target.value)} />}
        </Field>
        <Field label="At most">
          {(field) => (
            <Select {...field} value={limit} onChange={(event) => setLimit(event.target.value)}>
              {["10", "20", "50"].map((value) => (
                <option key={value} value={value}>
                  {value} jobs
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Button type="submit" className="sm:mt-[26px]" loading={load.isPending}>
          {load.isPending ? "Importing…" : "Import"}
        </Button>
      </form>
    </Card>
  );
}

function ImportResult({ result }: { result: IngestResult }) {
  return (
    <Card role="status" className="mt-5 max-w-3xl">
      <h2 className="font-bold">
        {result.created ? `${plural(result.created, "job")} added` : "No new jobs added"}
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">
        {result.duplicates > 0 && `${plural(result.duplicates, "duplicate")} skipped. `}
        {result.errors.length > 0 && `${plural(result.errors.length, "row")} could not be read.`}
      </p>
      {result.errors.length > 0 && (
        <ul className="mt-4 max-h-56 divide-y overflow-y-auto rounded-xl border px-4 text-sm">
          {result.errors.map((error) => (
            <li key={error.row} className="py-2">
              <span className="font-semibold">Line {error.row}:</span> {error.message}
            </li>
          ))}
        </ul>
      )}
      {result.created > 0 && (
        <Button asChild className="mt-5">
          <Link href="/jobs">See jobs</Link>
        </Button>
      )}
    </Card>
  );
}

function ManualJob() {
  const router = useRouter();
  const invalidate = useInvalidateMatches();
  const [required, setRequired] = useState<string[]>([]);
  const [preferred, setPreferred] = useState<string[]>([]);
  const create = useMutation({
    mutationFn: (json: object) => api<JobDetail>("/jobs", { method: "POST", json }),
    onSuccess: async (job) => {
      toast.success("Job added");
      await invalidate();
      router.push(`/jobs/${job.id}`);
    },
  });
  const errors = create.error instanceof ApiError ? create.error.fields : {};
  const formError = create.error && !Object.values(errors).length ? errorMessage(create.error) : errors[""];

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
    const number = (value?: string) => (value ? Number(value) : null);
    create.mutate({
      ...data,
      min_years: number(data.min_years),
      max_years: number(data.max_years),
      experience_level: data.experience_level || null,
      employment_type: data.employment_type || null,
      source_url: data.source_url || null,
      required_skills: required,
      preferred_skills: preferred,
    });
  };

  return (
    <Card>
      <CardHeader title="Add a single job" description="Only title, company, location and description are needed. The rest is read from the description if left empty." />
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
        <Field label="Title" error={errors.title}>
          {(field) => <Input {...field} name="title" required maxLength={200} />}
        </Field>
        <Field label="Company" error={errors.company}>
          {(field) => <Input {...field} name="company" required maxLength={200} />}
        </Field>
        <Field label="Location" error={errors.location}>
          {(field) => <Input {...field} name="location" required maxLength={200} placeholder="Pune, India or Remote" />}
        </Field>
        <Field label="Link to the posting" error={errors.source_url}>
          {(field) => <Input {...field} name="source_url" type="url" placeholder="https://" />}
        </Field>
        <Field label="Description" error={errors.description} className="sm:col-span-2">
          {(field) => <Textarea {...field} name="description" required minLength={30} maxLength={30000} rows={8} />}
        </Field>
        <Field label="Required skills" hint="Press Enter after each skill.">
          {(field) => <TagInput {...field} values={required} onChange={setRequired} placeholder="Python" />}
        </Field>
        <Field label="Preferred skills">{(field) => <TagInput {...field} values={preferred} onChange={setPreferred} placeholder="Docker" />}</Field>
        <Field label="Experience level">
          {(field) => (
            <Select {...field} name="experience_level">
              <option value="">Detect automatically</option>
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
            <Select {...field} name="employment_type">
              <option value="">Detect automatically</option>
              {EMPLOYMENT_TYPES.map((type) => (
                <option key={type} value={type}>
                  {EMPLOYMENT_LABELS[type]}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Minimum years">{(field) => <Input {...field} name="min_years" type="number" min={0} max={50} step="0.5" />}</Field>
        <Field label="Maximum years">{(field) => <Input {...field} name="max_years" type="number" min={0} max={50} step="0.5" />}</Field>
        <Field label="Education" error={errors.education_requirement} className="sm:col-span-2">
          {(field) => <Input {...field} name="education_requirement" maxLength={300} placeholder="Bachelor's degree in Computer Science" />}
        </Field>
        {formError && (
          <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm font-medium text-danger sm:col-span-2">
            {formError}
          </p>
        )}
        <div className="sm:col-span-2">
          <Button type="submit" loading={create.isPending}>
            Add job
          </Button>
        </div>
      </form>
    </Card>
  );
}
