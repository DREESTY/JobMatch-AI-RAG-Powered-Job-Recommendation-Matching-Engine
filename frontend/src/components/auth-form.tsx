"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useState } from "react";

import { api, ApiError, errorMessage } from "@/lib/api";
import type { User } from "@/lib/types";

import { Logo } from "./logo";
import { Button } from "./ui/button";
import { Field, Input } from "./ui/field";

/** Only same-site paths, so a crafted link cannot send users elsewhere after login. */
export function safeNextPath(next: string | null): string | null {
  return next && /^\/(?![/\\])/.test(next) ? next : null;
}

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const isRegister = mode === "register";
  const router = useRouter();
  const next = safeNextPath(useSearchParams().get("next"));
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
    else if (isRegister && data.password.length < 8) found.password = "Use at least 8 characters.";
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

  return (
    <div className="grid min-h-dvh lg:grid-cols-[1fr_1.1fr]">
      <aside className="hidden flex-col justify-between bg-navy p-12 text-white [background-image:radial-gradient(40rem_30rem_at_100%_100%,#5b38d8aa,transparent)] lg:flex">
        <Link href="/">
          <Logo />
        </Link>
        <p className="max-w-md text-[34px] leading-tight font-extrabold tracking-tight">Every score comes with its reasons.</p>
        <p className="max-w-sm text-sm leading-relaxed text-white/65">
          Your resume and imported jobs are visible to you only. You can delete them at any time in your settings.
        </p>
      </aside>
      <main className="flex items-center justify-center px-5 py-12">
        <div className="w-full max-w-sm">
          <Link href="/" className="mb-10 inline-block lg:hidden">
            <Logo />
          </Link>
          <h1 className="text-[28px] font-extrabold">{isRegister ? "Create your account" : "Welcome back"}</h1>
          <p className="mt-2 text-muted-foreground">
            {isRegister ? "Next, you upload your resume." : "Log in to see your matches."}
          </p>
          <form onSubmit={submit} noValidate className="mt-8 space-y-5">
            {isRegister && (
              <Field label="Name" error={errors.name}>
                {(field) => <Input {...field} name="name" autoComplete="name" />}
              </Field>
            )}
            <Field label="Email" error={errors.email}>
              {(field) => <Input {...field} name="email" type="email" autoComplete="email" />}
            </Field>
            <Field label="Password" error={errors.password} hint={isRegister ? "At least 8 characters." : undefined}>
              {(field) => <Input {...field} name="password" type="password" autoComplete={isRegister ? "new-password" : "current-password"} />}
            </Field>
            {errors.form && (
              <p role="alert" className="rounded-xl bg-danger-soft px-3.5 py-3 text-sm font-medium text-danger">
                {errors.form}
              </p>
            )}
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
        </div>
      </main>
    </div>
  );
}
