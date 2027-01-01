"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { type FormEvent, useEffect, useRef, useState, useSyncExternalStore } from "react";

import { api, ApiError, errorMessage } from "@/lib/api";
import { passwordProblem } from "@/lib/format";
import { useSignInOptions } from "@/lib/queries";
import type { MessageResponse } from "@/lib/types";

import { AuthLayout, FormError, PASSWORD_HINT } from "./auth-layout";
import { Button } from "./ui/button";
import { Field, Input } from "./ui/field";

const noSubscription = () => () => {};

/**
 * The token of an emailed link. It is in the part after #, which browsers do not send to
 * servers. Undefined until the page runs in the browser, empty if there is none.
 */
function useLinkToken(): string | undefined {
  return useSyncExternalStore(
    noSubscription,
    () => new URLSearchParams(window.location.hash.slice(1)).get("token") ?? "",
    () => undefined,
  );
}

export function LocalOutboxNote() {
  return (
    <p className="mt-4 rounded-xl bg-warning-soft px-3.5 py-3 text-sm">
      This development server has no email provider, so the message was not sent. Whoever runs the server can read it with <code className="font-semibold">python -m app.cli outbox</code>.
    </p>
  );
}

export function ForgotPassword() {
  const [invalid, setInvalid] = useState("");
  const options = useSignInOptions();
  const request = useMutation({ mutationFn: (email: string) => api<MessageResponse>("/auth/forgot-password", { method: "POST", json: { email } }) });
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const email = String(new FormData(event.currentTarget).get("email")).trim();
    const problem = /^\S+@\S+\.\S+$/.test(email) ? "" : "Enter a valid email address.";
    setInvalid(problem);
    if (!problem) request.mutate(email);
  };
  if (options.data?.email === false) {
    return (
      <AuthLayout title="Password reset is not available yet">
        <p role="status" className="mt-3 leading-relaxed text-muted-foreground">
          This site cannot send email at the moment, so it cannot send you a reset link.{options.data.google && " If your account is connected to Google, you can log in with Google instead."}
        </p>
        <Button asChild className="mt-8">
          <Link href="/login">Back to login</Link>
        </Button>
      </AuthLayout>
    );
  }
  if (request.data) {
    return (
      <AuthLayout title="Check your email">
        <p role="status" className="mt-3 leading-relaxed text-muted-foreground">
          {request.data.detail} Links work once and expire after 30 minutes. Look in your spam folder too.
        </p>
        {request.data.local_outbox && <LocalOutboxNote />}
        <div className="mt-8 flex flex-wrap gap-2">
          <Button asChild>
            <Link href="/login">Back to login</Link>
          </Button>
          <Button variant="ghost" onClick={() => request.reset()}>
            Use another address
          </Button>
        </div>
      </AuthLayout>
    );
  }
  return (
    <AuthLayout title="Forgot your password?" description="Enter the email address of your account to get a link for a new password.">
      <form onSubmit={submit} noValidate className="mt-8 space-y-5">
        <Field label="Email" error={invalid || undefined}>
          {(field) => <Input {...field} name="email" type="email" autoComplete="email" />}
        </Field>
        {request.error && <FormError>{errorMessage(request.error)}</FormError>}
        <Button type="submit" size="lg" className="w-full" loading={request.isPending}>
          Send link
        </Button>
      </form>
      <p className="mt-5 text-[13px] leading-relaxed text-muted-foreground">
        If you use “Continue with Google”, there is no JobMatch AI password to reset. JobMatch AI cannot change your Google password either.
      </p>
      <p className="mt-8 text-sm">
        <Link className="font-semibold text-primary hover:underline" href="/login">
          Back to login
        </Link>
      </p>
    </AuthLayout>
  );
}

function InvalidLink({ kind }: { kind: "reset" | "verify" }) {
  return (
    <AuthLayout title="This link does not work" description="It is incomplete, was already used or has expired.">
      <Button asChild size="lg" className="mt-8">
        {kind === "reset" ? <Link href="/forgot-password">Request a new link</Link> : <Link href="/settings">Get a new link in your settings</Link>}
      </Button>
    </AuthLayout>
  );
}

export function ResetPassword() {
  const token = useLinkToken();
  const queryClient = useQueryClient();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const check = useMutation({ mutationFn: (value: string) => api("/auth/verify-reset-token", { headers: { "X-Reset-Token": value } }) });
  const reset = useMutation({
    mutationFn: (new_password: string) => api<MessageResponse>("/auth/reset-password", { method: "POST", json: { token, new_password } }),
    onSuccess: () => {
      // The link is used up, and every session including the one of this browser has ended.
      window.history.replaceState(null, "", window.location.pathname);
      queryClient.clear();
    },
  });
  const { mutate } = check;
  useEffect(() => {
    if (token && token.length >= 20) mutate(token);
  }, [token, mutate]);

  if (reset.data) {
    return (
      <AuthLayout title="Password changed" description="You were logged out on all devices. Log in with your new password.">
        <Button asChild size="lg" className="mt-8">
          <Link href="/login">Log in</Link>
        </Button>
      </AuthLayout>
    );
  }
  const rejected = [check.error, reset.error].some((error) => error instanceof ApiError && error.code === "invalid_token");
  if (rejected || (token !== undefined && token.length < 20)) return <InvalidLink kind="reset" />;

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const { password = "", repeated = "" } = Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
    const found: Record<string, string> = {};
    const problem = passwordProblem(password);
    if (problem) found.password = problem;
    else if (password !== repeated) found.repeated = "The two passwords are different.";
    setErrors(found);
    if (!Object.keys(found).length) reset.mutate(password);
  };
  const serverProblem = reset.error instanceof ApiError ? reset.error.fields.new_password : undefined;
  return (
    <AuthLayout title="Choose a new password">
      <form onSubmit={submit} noValidate className="mt-8 space-y-5">
        <Field label="New password" hint={PASSWORD_HINT} error={errors.password ?? serverProblem}>
          {(field) => <Input {...field} name="password" type="password" autoComplete="new-password" maxLength={128} />}
        </Field>
        <Field label="Repeat new password" error={errors.repeated}>
          {(field) => <Input {...field} name="repeated" type="password" autoComplete="new-password" maxLength={128} />}
        </Field>
        {reset.error && !serverProblem && <FormError>{errorMessage(reset.error)}</FormError>}
        <Button type="submit" size="lg" className="w-full" loading={reset.isPending || check.isPending}>
          Change password
        </Button>
      </form>
    </AuthLayout>
  );
}

export function VerifyEmail() {
  const token = useLinkToken();
  const queryClient = useQueryClient();
  const verify = useMutation({
    mutationFn: (value: string) => api<MessageResponse>("/auth/verify-email", { method: "POST", json: { token: value } }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["me"] }),
  });
  const started = useRef(false);
  const { mutate } = verify;
  useEffect(() => {
    // The link works once, and React runs effects twice during development.
    if (!token || token.length < 20 || started.current) return;
    started.current = true;
    mutate(token);
  }, [token, mutate]);

  if (verify.data) {
    return (
      <AuthLayout title="Email address confirmed" description="Thank you. You can now recover your account through this address.">
        <Button asChild size="lg" className="mt-8">
          <Link href="/dashboard">Continue</Link>
        </Button>
      </AuthLayout>
    );
  }
  if ((token !== undefined && token.length < 20) || (verify.error instanceof ApiError && verify.error.code === "invalid_token")) return <InvalidLink kind="verify" />;
  return (
    <AuthLayout title="Confirming your email address">
      {verify.error ? (
        <div className="mt-6 space-y-4">
          <FormError>{errorMessage(verify.error)}</FormError>
          <Button onClick={() => token && mutate(token)}>Try again</Button>
        </div>
      ) : (
        <p role="status" className="mt-3 text-muted-foreground">
          One moment…
        </p>
      )}
    </AuthLayout>
  );
}
