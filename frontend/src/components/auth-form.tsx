"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useState } from "react";

import { api, ApiError, errorMessage } from "@/lib/api";
import { passwordProblem } from "@/lib/format";
import type { User } from "@/lib/types";

import { AuthLayout, FormError, PASSWORD_HINT } from "./auth-layout";
import { ConnectGoogle, googleProblem, GoogleOption } from "./google-sign-in";
import { Button } from "./ui/button";
import { Field, Input } from "./ui/field";

/** Only same-site paths, so a crafted link cannot send users elsewhere after login. */
export function safeNextPath(next: string | null): string | null {
  return next && /^\/(?![/\\])/.test(next) ? next : null;
}

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const isRegister = mode === "register";
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNextPath(params.get("next"));
  const google = params.get("google");
  const queryClient = useQueryClient();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [submitting, setSubmitting] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
    const found: Record<string, string> = {};
    if (isRegister && !data.name?.trim()) found.name = "Enter your name.";
    if (!/^\S+@\S+\.\S+$/.test(data.email ?? "")) found.email = "Enter a valid email address.";
    if (!data.password) found.password = "Enter your password.";
    else if (isRegister && passwordProblem(data.password)) found.password = passwordProblem(data.password)!;
    setErrors(found);
    if (Object.keys(found).length) return;

    setSubmitting(true);
    try {
      const { user } = await api<{ user: User }>(`/auth/${mode}`, { method: "POST", json: data });
      queryClient.clear();
      queryClient.setQueryData(["me"], user);
      router.replace(next ?? (isRegister ? "/profile" : "/dashboard"));
    } catch (error) {
      const fields = error instanceof ApiError ? error.fields : {};
      setErrors(Object.keys(fields).length ? fields : { form: errorMessage(error) });
      setSubmitting(false);
    }
  }

  if (google === "connect") return <ConnectGoogle />;
  const problem = googleProblem(google);
  return (
    <AuthLayout title={isRegister ? "Create your account" : "Welcome back"} description={isRegister ? "Next, you upload your resume." : "Log in to see your matches."}>
      {problem && (
        <div className="mt-6">
          <FormError>{problem}</FormError>
        </div>
      )}
      <GoogleOption next={next} />
      <form onSubmit={submit} noValidate className="mt-6 space-y-5">
        {isRegister && (
          <Field label="Name" error={errors.name}>
            {(field) => <Input {...field} name="name" autoComplete="name" />}
          </Field>
        )}
        <Field label="Email" error={errors.email}>
          {(field) => <Input {...field} name="email" type="email" autoComplete="email" />}
        </Field>
        <Field label="Password" error={errors.password} hint={isRegister ? PASSWORD_HINT : undefined}>
          {(field) => <Input {...field} name="password" type="password" autoComplete={isRegister ? "new-password" : "current-password"} />}
        </Field>
        {!isRegister && (
          <p className="text-sm">
            <Link className="font-semibold text-primary hover:underline" href="/forgot-password">
              Forgot password?
            </Link>
          </p>
        )}
        {errors.form && <FormError>{errors.form}</FormError>}
        <Button type="submit" size="lg" className="w-full" loading={submitting}>
          {isRegister ? "Create account" : "Log in"}
        </Button>
      </form>
      <p className="mt-8 text-sm text-muted-foreground">
        {isRegister ? "Already have an account? " : "New here? "}
        <Link className="font-semibold text-primary hover:underline" href={isRegister ? "/login" : "/register"}>
          {isRegister ? "Log in" : "Create an account"}
        </Link>
      </p>
    </AuthLayout>
  );
}
