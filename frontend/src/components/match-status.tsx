"use client";

import { RefreshCw, Sparkles, Upload } from "lucide-react";
import Link from "next/link";

import { useGenerate } from "@/lib/queries";

import { EmptyState } from "./states";
import { Button } from "./ui/button";

export function GenerateButton({ label = "Update matches", demo = false }: { label?: string; demo?: boolean }) {
  const generate = useGenerate(demo);
  return (
    <Button onClick={() => generate.mutate()} loading={generate.isPending}>
      {!generate.isPending && <RefreshCw aria-hidden />} {generate.isPending ? "Matching jobs…" : label}
    </Button>
  );
}

export function StaleNotice({ demo }: { demo?: boolean }) {
  return (
    <div role="status" className="mb-6 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-primary/25 bg-primary-soft px-5 py-4">
      <p className="text-sm font-medium">Your profile, ranking weights or the available jobs changed since these matches were calculated.</p>
      <GenerateButton demo={demo} />
    </div>
  );
}

export function NeedsProfile() {
  return (
    <EmptyState
      icon={Upload}
      title="Start with your resume"
      action={
        <Button asChild>
          <Link href="/profile">Upload resume</Link>
        </Button>
      }
    >
      Matches are calculated from your profile. Upload a resume, or fill in the profile by hand.
    </EmptyState>
  );
}

export function NeedsMatches({ demo }: { demo?: boolean }) {
  return (
    <EmptyState icon={Sparkles} title="No matches calculated yet" action={<GenerateButton label="Find my matches" demo={demo} />}>
      Your profile is ready. Compare it with the {demo ? "demo jobs" : "current jobs"} to get your recommendations.
    </EmptyState>
  );
}
