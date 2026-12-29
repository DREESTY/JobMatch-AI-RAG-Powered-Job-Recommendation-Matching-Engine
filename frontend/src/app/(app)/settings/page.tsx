"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { toast } from "sonner";

import { PASSWORD_HINT } from "@/components/auth-layout";
import { PageHeader } from "@/components/page-header";
import { ErrorState, Skeleton } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/field";
import { Switch } from "@/components/ui/switch";
import { api, ApiError, errorMessage } from "@/lib/api";
import { useInvalidateMatches, useMe, useSettings } from "@/lib/queries";
import { type RankingWeights, type User, type UserSettings, WEIGHT_KEYS } from "@/lib/types";

const WEIGHT_LABELS: Record<keyof RankingWeights, string> = {
  semantic: "Semantic similarity",
  required_skills: "Required skills",
  preferred_skills: "Preferred skills",
  experience: "Relevant experience",
  education: "Education",
  location: "Location",
  level: "Seniority level",
};

const PRIORITY_LABELS = { india_location: "India location", experience_level: "Level and type", employer_source: "Employer source", freshness: "Freshness" };

const LLM_STATUS = {
  ready: { label: "AI available", tone: "success" },
  missing_key: { label: "API key missing", tone: "warning" },
  unusable: { label: "Not usable", tone: "danger" },
  switched_off: { label: "Switched off", tone: "neutral" },
} as const;

export default function SettingsPage() {
  const me = useMe();
  const settings = useSettings();
  return (
    <>
      <title>Settings · JobMatch AI</title>
      <PageHeader title="Settings" />
      {settings.isPending || !me.data ? (
        <Skeleton className="h-96" />
      ) : settings.isError ? (
        <ErrorState error={settings.error} onRetry={() => settings.refetch()} />
      ) : (
        <div className="max-w-3xl space-y-5">
          <MatchingSettings key={JSON.stringify(settings.data)} settings={settings.data} />
          <AccountForm key={`${me.data.name}|${me.data.email}`} user={me.data} />
          <PasswordForm />
          <DeleteAccount />
        </div>
      )}
    </>
  );
}

function MatchingSettings({ settings }: { settings: UserSettings }) {
  const queryClient = useQueryClient();
  const invalidate = useInvalidateMatches();
  const [weights, setWeights] = useState(settings.ranking_weights);
  const total = WEIGHT_KEYS.reduce((sum, key) => sum + weights[key], 0);
  const changed = WEIGHT_KEYS.some((key) => weights[key] !== settings.ranking_weights[key]);
  const invalid = weights.semantic + weights.required_skills <= 0;

  const save = useMutation({
    mutationFn: (json: { ai_explanations_enabled: boolean; ranking_weights: RankingWeights | null }) =>
      api<UserSettings>("/account/settings", { method: "PUT", json }),
    onSuccess: async (updated) => {
      queryClient.setQueryData(["settings"], updated);
      toast.success("Settings saved");
      await invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  const stored = settings.uses_default_weights ? null : settings.ranking_weights;

  return (
    <>
      <Card>
        <CardHeader title="Ranking weights" description="How much each part counts towards your match scores. Update your matches afterwards to apply them." />
        <div className="space-y-4">
          {WEIGHT_KEYS.map((key) => (
            <label key={key} className="grid grid-cols-[1fr_3rem] items-center gap-x-4 gap-y-1 text-sm sm:grid-cols-[11rem_1fr_3rem]">
              <span className="font-semibold">{WEIGHT_LABELS[key]}</span>
              <input
                type="range"
                min={0}
                max={1}
                step={0.01}
                value={weights[key]}
                onChange={(event) => setWeights({ ...weights, [key]: event.target.valueAsNumber })}
                className="order-last col-span-2 w-full accent-primary sm:order-none sm:col-span-1"
              />
              <span className="text-right font-bold tabular-nums">{total ? Math.round((weights[key] / total) * 100) : 0}%</span>
            </label>
          ))}
        </div>
        {invalid && <p className="mt-4 text-sm font-medium text-danger">Semantic similarity and required skills cannot both be zero.</p>}
        <div className="mt-6 flex flex-wrap gap-2">
          <Button disabled={!changed || invalid} loading={save.isPending} onClick={() => save.mutate({ ai_explanations_enabled: settings.ai_explanations_enabled, ranking_weights: weights })}>
            Save weights
          </Button>
          <Button variant="outline" disabled={settings.uses_default_weights || save.isPending} onClick={() => save.mutate({ ai_explanations_enabled: settings.ai_explanations_enabled, ranking_weights: null })}>
            Restore defaults
          </Button>
        </div>
      </Card>
      <Card>
        <CardHeader title="Order of recommendations" description="Points added to the score to decide the order. They are listed separately for each job, and the operator of this server sets them." />
        <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          {Object.entries(PRIORITY_LABELS).map(([key, label]) => (
            <div key={key}>
              <dt className="text-[13px] text-muted-foreground">{label}</dt>
              <dd className="font-bold tabular-nums">up to {settings.ranking_priorities[key as keyof typeof PRIORITY_LABELS]}</dd>
            </div>
          ))}
        </dl>
      </Card>
      <Card>
        <CardHeader title="AI explanations" action={<Badge tone={LLM_STATUS[settings.llm_status].tone}>{LLM_STATUS[settings.llm_status].label}</Badge>} />
        {settings.llm_provider && (
          <p className="mb-4 text-sm text-muted-foreground">
            Provider: <span className="font-semibold text-foreground">{settings.llm_provider}</span> · Model: <span className="font-semibold text-foreground">{settings.llm_model}</span>
          </p>
        )}
        {settings.llm_status !== "ready" && (
          <p role="note" className="mb-5 rounded-xl bg-warning-soft px-4 py-3 text-sm">
            {settings.llm_status === "missing_key" ? (
              <>
                No API key is set, so explanations are rule-based. The operator can set <code className="font-semibold">{settings.llm_setting}</code> on the server.
              </>
            ) : settings.llm_status === "unusable" ? (
              "The AI provider is set up incorrectly on the server, so explanations are rule-based."
            ) : (
              "AI is switched off on this server, so explanations are rule-based."
            )}
          </p>
        )}
        <label className="flex items-start justify-between gap-6">
          <span className="text-sm leading-relaxed">
            <span className="font-semibold">Allow AI-written match explanations</span>
            <span className="mt-1 block text-muted-foreground">
              When you ask for one, your profile and the job are sent to the AI provider, without your name, email or phone number. Every explanation is labelled as AI-generated or rule-based. Scores never depend on the AI.
            </span>
          </span>
          <Switch
            aria-label="Allow AI-written match explanations"
            checked={settings.ai_explanations_enabled}
            disabled={save.isPending}
            onCheckedChange={(enabled) => save.mutate({ ai_explanations_enabled: enabled, ranking_weights: stored })}
          />
        </label>
      </Card>
    </>
  );
}

function AccountForm({ user }: { user: User }) {
  const queryClient = useQueryClient();
  const [name, setName] = useState(user.name);
  const [email, setEmail] = useState(user.email);
  const [password, setPassword] = useState("");
  const emailChanged = email.trim().toLowerCase() !== user.email;
  const save = useMutation({
    mutationFn: () => api<User>("/account", { method: "PUT", json: { name, email, current_password: password } }),
    onSuccess: async (updated) => {
      queryClient.setQueryData(["me"], updated);
      await queryClient.invalidateQueries({ queryKey: ["profile"] });
      toast.success("Account updated");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  return (
    <Card>
      <CardHeader title="Account" />
      <form
        className="grid gap-4 sm:grid-cols-2"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate();
        }}
      >
        <Field label="Name">
          {(field) => <Input {...field} required maxLength={120} autoComplete="name" value={name} onChange={(event) => setName(event.target.value)} />}
        </Field>
        <Field label="Email" hint={user.email_verified ? "Confirmed." : "Not confirmed yet."}>
          {(field) => <Input {...field} required type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} />}
        </Field>
        {emailChanged && (
          <Field label="Current password" hint="Needed to change your email.">
            {(field) => <Input {...field} required type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} />}
          </Field>
        )}
        <div className="sm:col-span-2">
          <Button type="submit" disabled={name.trim() === user.name && !emailChanged} loading={save.isPending}>
            Save account
          </Button>
        </div>
      </form>
    </Card>
  );
}

function PasswordForm() {
  const change = useMutation({
    mutationFn: ({ json }: { json: object; form: HTMLFormElement }) => api("/account/password", { method: "POST", json }),
    onSuccess: (_, { form }) => {
      form.reset();
      toast.success("Password changed. Other devices were logged out.");
    },
  });
  const wrong = change.error instanceof ApiError && change.error.status === 403;
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    change.mutate({ json: Object.fromEntries(new FormData(form)), form });
  };
  return (
    <Card>
      <CardHeader title="Password" />
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={submit}>
        <Field label="Current password" error={wrong ? errorMessage(change.error) : undefined}>
          {(field) => <Input {...field} required name="current_password" type="password" autoComplete="current-password" />}
        </Field>
        <Field label="New password" hint={PASSWORD_HINT} error={change.error && !wrong ? ((change.error instanceof ApiError && change.error.fields.new_password) || errorMessage(change.error)) : undefined}>
          {(field) => <Input {...field} required minLength={8} maxLength={128} name="new_password" type="password" autoComplete="new-password" />}
        </Field>
        <div className="sm:col-span-2">
          <Button type="submit" loading={change.isPending}>
            Change password
          </Button>
        </div>
      </form>
    </Card>
  );
}

function DeleteAccount() {
  const [open, setOpen] = useState(false);
  const remove = useMutation({
    mutationFn: (password: string) => api("/account/delete", { method: "POST", json: { password } }),
    // A full page load drops all cached data of the deleted user.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    onSuccess: () => window.location.assign("/"),
  });
  return (
    <Card>
      <CardHeader title="Delete account" description="Removes your account, profile, resume file, imported jobs and match results. This cannot be undone." />
      {open ? (
        <form
          className="flex flex-wrap items-start gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            remove.mutate(String(new FormData(event.currentTarget).get("password")));
          }}
        >
          <Field label="Confirm with your password" className="w-full max-w-xs" error={remove.error ? errorMessage(remove.error) : undefined}>
            {(field) => <Input {...field} required autoFocus name="password" type="password" autoComplete="current-password" />}
          </Field>
          <div className="flex gap-2 sm:mt-[26px]">
            <Button type="submit" variant="danger" loading={remove.isPending}>
              Delete permanently
            </Button>
            <Button variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <Button variant="outline" className="text-danger" onClick={() => setOpen(true)}>
          Delete my account
        </Button>
      )}
    </Card>
  );
}
