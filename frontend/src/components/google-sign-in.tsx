"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import type { FormEvent } from "react";

import { api, errorMessage } from "@/lib/api";
import type { SignInOptions, User } from "@/lib/types";

import { AuthLayout, FormError } from "./auth-layout";
import { Button } from "./ui/button";
import { Field, Input } from "./ui/field";

/** Codes that the server adds to the address of the login page. */
const PROBLEMS: Record<string, string> = {
  google_cancelled: "You cancelled signing in with Google.",
  google_expired: "This sign-in has expired. Please start again.",
  google_unverified: "Google has not verified the email address of this account, so it cannot be used here.",
  google_conflict: "The account with this email address belongs to a different Google account.",
  google_not_configured: "Sign-in with Google is not set up on this server.",
  rate_limited: "Too many attempts. Please try again in ten minutes.",
};
export const googleProblem = (code: string | null) => (code && code !== "connect" ? (PROBLEMS[code] ?? "Signing in with Google failed. Please try again.") : null);

export const googleStartUrl = (next?: string | null) => `/api/auth/google/start${next ? `?next=${encodeURIComponent(next)}` : ""}`;

function GoogleMark() {
  return (
    <svg viewBox="0 0 18 18" aria-hidden>
      <path fill="#4285F4" d="M17.64 9.2c0-.64-.06-1.25-.16-1.84H9v3.48h4.84a4.14 4.14 0 0 1-1.8 2.72v2.26h2.92c1.7-1.57 2.68-3.88 2.68-6.62Z" />
      <path fill="#34A853" d="M9 18c2.43 0 4.47-.8 5.96-2.18l-2.92-2.26c-.8.54-1.84.86-3.04.86-2.34 0-4.32-1.58-5.03-3.71H.96v2.33A9 9 0 0 0 9 18Z" />
      <path fill="#FBBC05" d="M3.97 10.71a5.41 5.41 0 0 1 0-3.42V4.96H.96a9 9 0 0 0 0 8.08l3.01-2.33Z" />
      <path fill="#EA4335" d="M9 3.58c1.32 0 2.5.45 3.44 1.35l2.58-2.59A9 9 0 0 0 .96 4.96l3.01 2.33C4.68 5.16 6.66 3.58 9 3.58Z" />
    </svg>
  );
}

export function GoogleLink({ next, children = "Continue with Google" }: { next?: string | null; children?: string }) {
  return (
    <Button asChild variant="outline" size="lg" className="w-full">
      {/* The server answers with a redirect to Google, which only a full page load can follow. */}
      <a href={googleStartUrl(next)}>
        <GoogleMark />
        {children}
      </a>
    </Button>
  );
}

/** Above the email form. Absent if the operator of a public server has not set it up. */
export function GoogleOption({ next }: { next: string | null }) {
  const options = useQuery({ queryKey: ["sign-in-options"], queryFn: () => api<SignInOptions>("/auth/options"), staleTime: Infinity });
  if (!options.data?.google && !options.data?.google_setup_hint) return null;
  return (
    <div className="mt-8">
      {options.data.google ? (
        <GoogleLink next={next} />
      ) : (
        <>
          <Button variant="outline" size="lg" className="w-full" disabled aria-describedby="google-hint">
            <GoogleMark />
            Continue with Google
          </Button>
          <p id="google-hint" className="mt-2 text-[13px] text-muted-foreground">
            Not set up on this development server yet. It needs <code className="font-semibold">GOOGLE_CLIENT_ID</code> and <code className="font-semibold">GOOGLE_CLIENT_SECRET</code>.
          </p>
        </>
      )}
      <p className="mt-6 flex items-center gap-3 text-[13px] text-muted-foreground before:h-px before:flex-1 before:bg-border after:h-px after:flex-1 after:bg-border">or continue with email</p>
    </div>
  );
}

/** After signing in with Google, if an account with the same address already has a password. */
export function ConnectGoogle() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const connect = useMutation({
    mutationFn: (password: string) => api<{ user: User; next: string | null }>("/auth/google/link", { method: "POST", json: { password } }),
    onSuccess: ({ user, next }) => {
      queryClient.clear();
      queryClient.setQueryData(["me"], user);
      router.replace(next ?? "/dashboard");
    },
  });
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    connect.mutate(String(new FormData(event.currentTarget).get("password")));
  };
  return (
    <AuthLayout title="Connect your Google account" description="You already have an account with this email address. Enter its password once to use Google from now on. Your profile and resume stay as they are.">
      <form onSubmit={submit} className="mt-8 space-y-5">
        <Field label="JobMatch AI password">{(field) => <Input {...field} required name="password" type="password" autoComplete="current-password" maxLength={128} />}</Field>
        <p className="text-sm">
          <Link className="font-semibold text-primary hover:underline" href="/forgot-password">
            Forgot password?
          </Link>
        </p>
        {connect.error && <FormError>{errorMessage(connect.error)}</FormError>}
        <Button type="submit" size="lg" className="w-full" loading={connect.isPending || connect.isSuccess}>
          Connect and log in
        </Button>
      </form>
      <p className="mt-8 text-sm">
        <Link className="font-semibold text-primary hover:underline" href="/login">
          Back to login
        </Link>
      </p>
    </AuthLayout>
  );
}
